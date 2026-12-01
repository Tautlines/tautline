"""Optional Git-branch transport for advisory work records.

The active checkout and index are never touched. Every writer overlays only its random clone
namespace onto a freshly fetched tree and uses an ordinary fast-forward push. Startup may read
an explicitly labelled cache; network failure never invalidates a successful local declaration.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import signal
import stat
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from .util import child_env

SCHEMA = "tautline-work/v1"
MARKER = ".tautline-work.json"
BRANCH_SCHEMA = "tautline-work-branch/v1"
MAX_RECORDS = 256
MAX_SCAN_RECORDS = 4096
RETIRED_RECORDS = 32
RETENTION_SECONDS = 7 * 24 * 3600
TERMINAL = {"completed", "abandoned"}
MAX_RECORD_BYTES = 16_384
MAX_CACHE_BYTES = MAX_RECORDS * MAX_RECORD_BYTES + 65_536
_FIELDS = {"schema", "lane", "goal", "branch", "paths", "interfaces", "dependsOn", "item", "pr", "blocker", "status", "updatedAt", "expiresHours"}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_NAMESPACE = re.compile(r"^[a-f0-9]{32}$")


class SyncError(ValueError):
    pass


class MetadataError(SyncError):
    pass


def _run(root: Path, args: list[str], deadline: float, *, data: bytes | None = None, env: dict | None = None, check: bool = True):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise SyncError("synchronization time budget expired")
    process_env = child_env(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", SSH_ASKPASS_REQUIRE="never")
    # Respect Git SSH transport/key selection. No terminal, stdin, or askpass is available;
    # the shared deadline still bounds a misbehaving custom transport.
    if env:
        process_env.update(env)
    try:
        child = subprocess.Popen(
            ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null", *args],
            stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=process_env, start_new_session=True,
        )
        try:
            stdout, stderr = child.communicate(data, timeout=remaining)
        except subprocess.TimeoutExpired as exc:
            # Killing the whole group also closes pipes held by an SSH/credential helper child.
            # A group that is already gone is not an error (macOS answers EPERM, not ESRCH, when
            # only zombies are left); without this the timeout was reported as "could not start".
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            try:
                child.communicate(timeout=0.2)
            except subprocess.TimeoutExpired:
                for stream in (child.stdout, child.stderr):
                    if stream:
                        stream.close()
            raise SyncError("synchronization time budget expired") from exc
    except OSError as exc:
        raise SyncError("Git synchronization could not start") from exc
    result = subprocess.CompletedProcess(args, child.returncode, stdout, stderr)
    if check and result.returncode:
        # Git stderr can contain private remote URLs, credentials, or local filesystem paths.
        raise SyncError("Git synchronization failed; cached declarations remain available")
    return result


def _json_read(path: Path, limit: int = MAX_CACHE_BYTES):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise SyncError("coordination cache is not a regular file")
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise SyncError("coordination cache exceeds size limit")
    return json.loads(raw)


def _atomic(path: Path, value) -> None:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "backslashreplace") + b"\n"
    fd, temporary = tempfile.mkstemp(prefix=".sync-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _locations(target: Path, config: dict) -> tuple[Path, str]:
    common = _run(target, ["rev-parse", "--path-format=absolute", "--git-common-dir"], time.monotonic() + 1).stdout.decode().strip()
    base = Path(common) / "tautline" / "work-git"
    if base.is_symlink() or base.parent.is_symlink():
        raise SyncError("coordination cache directory must not be a symlink")
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    identity = base / "identity.json"
    if not identity.exists():
        fd, temporary = tempfile.mkstemp(prefix=".identity-", dir=base)
        try:
            with os.fdopen(fd, "w") as stream:
                json.dump({"namespace": uuid.uuid4().hex}, stream)
            try:
                os.link(temporary, identity)
            except FileExistsError:
                pass
        finally:
            Path(temporary).unlink(missing_ok=True)
    stored_identity = _json_read(identity, 4096)
    if not isinstance(stored_identity, dict):
        raise SyncError("invalid local coordination identity")
    namespace = stored_identity.get("namespace", "")
    if not isinstance(namespace, str) or not _NAMESPACE.fullmatch(namespace):
        raise SyncError("invalid local coordination identity")
    # Local-only binding detects copied Git directories. Paths may change on a rename;
    # retain identity while the underlying directory is still the same. Never publish it.
    info = Path(common).stat()
    binding = [str(Path(common).resolve()), info.st_dev, info.st_ino]
    if stored_identity.get("binding") != binding:
        identity_lock = os.open(base / "identity.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(identity_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            current_identity = _json_read(identity, 4096)
            if not isinstance(current_identity, dict) or not _NAMESPACE.fullmatch(str(current_identity.get("namespace", ""))):
                raise SyncError("invalid local coordination identity")
            namespace = current_identity["namespace"]
            previous_binding = current_identity.get("binding")
            if previous_binding is not None and (
                not isinstance(previous_binding, list) or len(previous_binding) != 3
                or previous_binding[1:] != binding[1:]
            ):
                namespace = uuid.uuid4().hex
            if previous_binding != binding:
                _atomic(identity, {"namespace": namespace, "binding": binding})
        finally:
            os.close(identity_lock)
    key = hashlib.sha256((config["remote"] + "\0" + config["branch"]).encode()).hexdigest()[:24]
    cache = base / key
    if cache.is_symlink():
        raise SyncError("coordination cache directory must not be a symlink")
    cache.mkdir(exist_ok=True, mode=0o700)
    return cache, namespace


def validate_record(record: object, namespace: str | None = None, lane: str | None = None) -> dict:
    """Validate untrusted branch/cache data without consulting the remote owner's filesystem."""
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        raise MetadataError("invalid remote record schema")
    if set(record) != _FIELDS | {"namespace"}:
        raise MetadataError("invalid remote record fields")
    source = record.get("namespace")
    name = record.get("lane")
    if not isinstance(source, str) or not _NAMESPACE.fullmatch(source) or (namespace and namespace != source):
        raise MetadataError("invalid remote record namespace")
    if not isinstance(name, str) or not _ID.fullmatch(name) or (lane and lane != name):
        raise MetadataError("invalid remote record lane")
    for key in ("goal", "branch", "item", "pr", "blocker"):
        value = record.get(key)
        if not isinstance(value, str) or len(value) > 8000 or (key in {"goal", "branch"} and not value.strip()):
            raise MetadataError("invalid remote record text")
    for key in ("paths", "interfaces", "dependsOn"):
        values = record.get(key)
        if not isinstance(values, list) or len(values) > 64 or any(not isinstance(v, str) or not v.strip() or len(v) > 1000 for v in values):
            raise MetadataError("invalid remote record scope")
    for value in record["paths"]:
        path = PurePosixPath(value)
        if path.is_absolute() or ".." in path.parts or "\\" in value or any(c in value for c in "*?[]") or str(path) != value:
            raise MetadataError("invalid remote record path")
    if record.get("status") not in {"active", "blocked", "completed", "abandoned"}:
        raise MetadataError("invalid remote record status")
    for key in ("updatedAt", "expiresHours"):
        value = record.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1e15 or not math.isfinite(value):
            raise MetadataError("invalid remote record timestamp")
    if not 1 <= record["expiresHours"] <= 168:
        raise MetadataError("invalid remote record expiry")
    if len(json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "backslashreplace")) + 1 > MAX_RECORD_BYTES:
        raise MetadataError("invalid remote record size")
    return record


def retained(records: list[dict], now: float | None = None) -> list[dict]:
    """Bound the live coordination view, not the number of tasks ever performed."""
    now = time.time() if now is None else now
    live = [r for r in records if r["status"] not in TERMINAL
            and now - r["updatedAt"] <= r["expiresHours"] * 3600 + RETENTION_SECONDS]
    if len(live) > MAX_RECORDS:
        raise MetadataError("active declaration limit exceeded")
    retired = sorted((r for r in records if r["status"] in TERMINAL
                      and now - r["updatedAt"] <= RETENTION_SECONDS),
                     key=lambda r: (r["updatedAt"], r["lane"]), reverse=True)
    return live + retired[:min(RETIRED_RECORDS, MAX_RECORDS - len(live))]


def _public(records: list[dict], namespace: str, known: list[dict] | None = None) -> list[dict]:
    published = {r["lane"]: r for r in known or [] if r["namespace"] == namespace}
    result = []
    for record in records:
        # Never retroactively publish private retired history when Git mode is enabled.
        previous = published.get(record["lane"])
        if record["status"] in TERMINAL and not previous and not record.get("shareRetired"):
            continue
        # Removed/changed worktrees no longer assert a current scope to peers. Local history
        # still explains why the declaration is stale; no timestamps or status are invented.
        if record.get("state") == "STALE" and record.get("reason") in {
            "worktree removed or unavailable", "worktree changed branch"
        }:
            continue
        public = {key: record[key] for key in _FIELDS if key in record}
        public["namespace"] = namespace
        if record["status"] in TERMINAL and not record.get("shareRetired"):
            # Lane reuse is not proof this goal/scope was ever shared. A legacy/local-only
            # completion can retire the last public intent, never export new private text.
            public = dict(previous)
            if previous["status"] not in TERMINAL:
                public.update(status=record["status"], updatedAt=record["updatedAt"])
        result.append(validate_record(public))
    return sorted(retained(result), key=lambda record: record["lane"])


def _fetch(target: Path, config: dict, cache: Path, deadline: float) -> str | None:
    ref = "refs/heads/" + config["branch"]
    local_ref = "refs/tautline/work/" + cache.name
    result = _run(target, ["fetch", "--quiet", "--recurse-submodules=no", "--no-tags", "--no-write-fetch-head", config["remote"], "+" + ref + ":" + local_ref], deadline, check=False)
    if result.returncode:
        exists = _run(target, ["ls-remote", "--exit-code", "--refs", config["remote"], ref], deadline, check=False)
        if exists.returncode == 2 and not exists.stdout.strip():
            return None
        raise SyncError("remote unavailable; showing cached declarations")
    return _run(target, ["rev-parse", local_ref], deadline).stdout.decode().strip()


def _read_tree(target: Path, tip: str | None, deadline: float) -> tuple[list[dict], str]:
    if tip is None:
        return [], ""
    listing = _run(target, ["ls-tree", "-r", "-z", "-l", tip], deadline).stdout
    entries = []
    problems = []
    for raw in listing.split(b"\0"):
        if not raw:
            continue
        meta, raw_path = raw.split(b"\t", 1)
        mode, kind, object_id, size = meta.split()
        path = raw_path.decode("utf-8", errors="replace")
        if path != MARKER and not path.startswith("records/"):
            raise MetadataError("configured branch is not a Tautline metadata branch")
        if len(entries) >= MAX_SCAN_RECORDS + 1:
            problems.append("remote record limit exceeded")
            break
        if mode != b"100644" or kind != b"blob" or not size.isdigit() or int(size) > MAX_RECORD_BYTES:
            problems.append("invalid remote record type or size")
            continue
        entries.append((path, object_id.decode(), int(size)))
    if not any(path == MARKER for path, _, _ in entries):
        raise MetadataError("configured branch is not a Tautline metadata branch")
    objects = _run(target, ["cat-file", "--batch"], deadline, data="".join(sha + "\n" for _, sha, _ in entries).encode()).stdout
    offset = 0
    records = []
    for path, sha, size in entries:
        end = objects.find(b"\n", offset)
        header = objects[offset:end].split()
        if header != [sha.encode(), b"blob", str(size).encode()]:
            raise MetadataError("invalid metadata branch object")
        raw = objects[end + 1:end + 1 + size]
        offset = end + 2 + size
        try:
            value = json.loads(raw)
            if path == MARKER:
                if value != {"schema": BRANCH_SCHEMA}:
                    raise MetadataError("configured branch is not a Tautline metadata branch")
            else:
                parts = path.split("/")
                if len(parts) != 3 or not parts[2].endswith(".json"):
                    raise ValueError("invalid record path")
                records.append(validate_record(value, parts[1], parts[2][:-5]))
        except (ValueError, TypeError) as exc:
            if path == MARKER:
                raise MetadataError("configured branch is not a Tautline metadata branch") from exc
            problems.append("invalid remote declaration ignored")
    return records, "; ".join(dict.fromkeys(problems))


def _publish(target: Path, config: dict, cache: Path, namespace: str, records: list[dict], tip: str | None, deadline: float, *, remote: list[dict] | None = None) -> bool:
    fd, index_name = tempfile.mkstemp(prefix=".index-", dir=cache)
    os.close(fd)
    Path(index_name).unlink()
    env = {"GIT_INDEX_FILE": index_name, "GIT_AUTHOR_NAME": "Tautline", "GIT_AUTHOR_EMAIL": "tautline@localhost", "GIT_COMMITTER_NAME": "Tautline", "GIT_COMMITTER_EMAIL": "tautline@localhost"}
    try:
        _run(target, ["read-tree", tip] if tip else ["read-tree", "--empty"], deadline, env=env)
        listing = _run(target, ["ls-files", "--stage", "-z"], deadline, env=env).stdout
        existing = {}
        for entry in listing.split(b"\0"):
            if entry:
                meta, path = entry.split(b"\t", 1)
                existing[path.decode("utf-8", "surrogateescape")] = meta.split()[1].decode()
        combined = [r for r in remote or [] if r["namespace"] != namespace] + records
        keep = retained(combined)
        keep_paths = {f"records/{r['namespace']}/{r['lane']}.json" for r in keep}
        known_paths = {f"records/{r['namespace']}/{r['lane']}.json" for r in remote or []}
        fmt = _run(target, ["rev-parse", "--show-object-format"], deadline).stdout.decode().strip()
        if fmt not in {"sha1", "sha256"}:
            raise MetadataError("unsupported Git object format")
        updates = [f"0 {'0' * (40 if fmt == 'sha1' else 64)}\t{path}\n"
                   for path in existing if path not in keep_paths and
                   (path in known_paths or re.fullmatch(rf"records/{namespace}/[A-Za-z0-9][A-Za-z0-9_-]{{0,63}}\.json", path))]
        # Peer blobs remain byte-for-byte unchanged; only this clone's current records are written.
        values = [(MARKER, {"schema": BRANCH_SCHEMA})] + [
            (f"records/{namespace}/{r['lane']}.json", r) for r in records
            if f"records/{namespace}/{r['lane']}.json" in keep_paths]
        for path, value in values:
            raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "backslashreplace") + b"\n"
            sha = hashlib.new(fmt, b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
            if existing.get(path) == sha:
                continue
            actual = _run(target, ["hash-object", "-w", "--stdin"], deadline, data=raw).stdout.decode().strip()
            if actual != sha:
                raise MetadataError("Git blob identity mismatch")
            updates.append(f"100644 {sha}\t{path}\n")
        if updates:
            _run(target, ["update-index", "--index-info"], deadline, data="".join(updates).encode(), env=env)
        tree = _run(target, ["write-tree"], deadline, env=env).stdout.decode().strip()
        if tip and tree == _run(target, ["rev-parse", tip + "^{tree}"], deadline).stdout.decode().strip():
            return True
        args = ["commit-tree", tree, "-m", "Update advisory work declarations [skip ci]"]
        if tip:
            args.extend(["-p", tip])
        commit = _run(target, args, deadline, env=env).stdout.decode().strip()
        result = _run(target, ["push", "--quiet", "--recurse-submodules=no", config["remote"], commit + ":refs/heads/" + config["branch"]], deadline, check=False)
        return result.returncode == 0
    finally:
        Path(index_name).unlink(missing_ok=True)
        Path(index_name + ".lock").unlink(missing_ok=True)


def _cached(path: Path) -> dict:
    try:
        stored = _json_read(path)
        if not isinstance(stored, dict):
            return {}
    except (OSError, ValueError, TypeError):
        return {}
    records = stored.get("records", [])
    if not isinstance(records, list) or len(records) > MAX_RECORDS:
        return {}
    try:
        stored["records"] = [validate_record(record) for record in records]
    except (ValueError, TypeError):
        return {}
    now = time.time()
    timestamps = [stored.get(key) for key in ("lastSuccess", "lastAttempt")]
    valid = all(value is None or (
        not isinstance(value, bool) and isinstance(value, (int, float))
        and 0 < value <= now and math.isfinite(value)
    ) for value in timestamps)
    valid = valid and isinstance(stored.get("state"), str) and stored["state"] in {"fresh", "cached", "offline", "pending", "unknown"}
    valid = valid and isinstance(stored.get("pending"), bool)
    valid = valid and isinstance(stored.get("error"), str) and len(stored["error"]) <= 1000
    if not valid:
        stored.update(lastSuccess=None, lastAttempt=None, state="unknown", pending=False,
                      error="cached synchronization metadata is invalid; remote freshness is unknown")
    if stored.get("lastSuccess") is None and stored.get("state") in {"fresh", "cached"}:
        stored["state"] = "unknown"
    return stored

def _digest(records: list[dict]) -> str:
    ordered = sorted(records, key=lambda r: (r["namespace"], r["lane"]))
    return hashlib.sha256(json.dumps(ordered, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def sync(target: Path, config: dict, records: list[dict], *, publish: bool = False, force: bool = False, refresh: bool = True, load_local: Callable[[], list[dict]] | None = None) -> dict:
    """Return validated cached/remote records and explicit synchronization health.

    Configuration is validated by the adapter. `refresh=False` never contacts a remote;
    failed publication is retained as pending and retried on the next due automatic refresh.
    Filesystem callers supply `load_local` so publication re-reads the authoritative atomic
    local records under the synchronization lock, independent of snapshot age or wall clocks.
    """
    result: dict = {"namespace": "", "records": [], "sync": {"state": "unknown", "lastSuccess": None, "lastAttempt": None, "pending": publish, "remote": config["remote"], "branch": config["branch"], "error": "", "syncIntervalSeconds": config.get("syncIntervalSeconds", 60)}}
    lock_fd = None
    lock_acquired = False
    cache = None
    stored = {}
    published_hash = None
    try:
        cache, namespace = _locations(target, config)
        result["namespace"] = namespace
        cache_file = cache / "state.json"
        stored = _cached(cache_file)
        result["records"] = stored.get("records", [])
        meta = result["sync"]
        meta.update({key: stored[key] for key in ("lastSuccess", "lastAttempt", "pending", "error") if key in stored})
        local = _public(records, namespace, result["records"])
        local_hash = _digest(local)
        published_hash = stored.get("publishedHash")
        meta["pending"] = bool(meta["pending"] or publish or (local_hash != published_hash and (local or published_hash is not None)))
        meta["state"] = stored.get("state", "unknown")
        if meta["pending"] and meta["state"] in {"fresh", "cached"}:
            meta["state"] = "pending"
        if not refresh:
            if meta["state"] == "fresh":
                meta["state"] = "cached"
            return result
        now = time.time()
        age = now - (meta["lastAttempt"] or 0)
        if not publish and not force and 0 <= age < config.get("syncIntervalSeconds", 60):
            if meta["state"] == "fresh":
                meta["state"] = "cached"
            return result
        lock_fd = os.open(cache / "sync.lock", os.O_RDWR | os.O_CREAT | os.O_NONBLOCK | os.O_NOFOLLOW, 0o600)
        if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
            raise SyncError("coordination synchronization lock is not a regular file")
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lock_acquired = True
        except BlockingIOError:
            meta.update(state="cached" if meta["state"] == "fresh" else meta["state"], error="another local synchronization is in progress")
            return result
        # A previous holder may have completed between our initial cache read and this lock.
        latest = _cached(cache_file)
        if latest:
            result["records"] = latest.get("records", [])
            meta["lastSuccess"] = latest.get("lastSuccess")
            published_hash = latest.get("publishedHash")
            meta["pending"] = bool(meta["pending"] or latest.get("pending"))
        deadline = time.monotonic() + config.get("timeoutSeconds", 2)
        meta["lastAttempt"] = now
        fetch_urls = _run(target, ["remote", "get-url", "--all", config["remote"]], deadline).stdout.splitlines()
        push_urls = _run(target, ["remote", "get-url", "--push", "--all", config["remote"]], deadline).stdout.splitlines()
        if len(fetch_urls) != 1 or fetch_urls != push_urls:
            raise MetadataError("coordination remote must have one matching fetch and push URL; configure a dedicated remote")
        rejected_tip = object()
        for _ in range(3):
            tip = _fetch(target, config, cache, deadline)
            remote, problems = _read_tree(target, tip, deadline)
            result["records"] = retained(remote)
            meta.update(lastSuccess=time.time(), error=problems)
            if load_local is not None:
                # A sibling may have replaced a record after the caller took its snapshot.
                # Re-read for every retry; timestamps cannot order writes after clock rollback.
                local = _public(load_local(), namespace, remote)
                local_hash = _digest(local)
                meta["pending"] = bool(meta["pending"] or (local_hash != published_hash and (local or published_hash is not None)))
            # Reconcile deletions and expired history even when no live scope changed.
            if not local and load_local is None:
                local = _public(records, namespace, remote)
                local_hash = _digest(local)
            own_remote = [r for r in remote if r["namespace"] == namespace]
            desired = retained([r for r in remote if r["namespace"] != namespace] + local)
            desired_own = [r for r in desired if r["namespace"] == namespace]
            meta["pending"] = _digest(own_remote) != _digest(desired_own)
            if tip == rejected_tip:
                meta.update(state="unknown" if problems else ("pending" if meta["pending"] else "fresh"),
                            error="publication rejected (permission or branch rule); fetched peer view is current" if meta["pending"] else problems)
                if not meta["pending"]:
                    published_hash = local_hash
                break
            # Fold peer-history cleanup into an actual owner update. A reader with no
            # changed claims must not attempt writes merely to maintain someone else's history.
            if meta["pending"]:
                if not _publish(target, config, cache, namespace, local, tip, deadline, remote=remote):
                    rejected_tip = tip
                    continue
                result["records"] = desired
                meta["pending"] = False
                published_hash = local_hash
                if load_local is not None:
                    current = _public(load_local(), namespace, result["records"])
                    current_desired = retained([r for r in desired if r["namespace"] != namespace] + current)
                    current_own = [r for r in current_desired if r["namespace"] == namespace]
                    meta["pending"] = _digest(current_own) != _digest(desired_own)
                    if meta["pending"] and not problems:
                        meta["error"] = "local declarations changed during synchronization; publication remains pending"
            else:
                published_hash = local_hash
            meta["state"] = "unknown" if problems else ("pending" if meta["pending"] else "fresh")
            break
        else:
            raise SyncError("remote changed during synchronization; publication remains pending")
    except MetadataError as exc:
        result["sync"].update(state="unknown", error=str(exc))
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        message = str(exc) if isinstance(exc, SyncError) else "coordination synchronization unavailable; cached declarations may be stale"
        result["sync"].update(state="offline", error=message)
    finally:
        if lock_fd is not None:
            try:
                if cache is not None and lock_acquired:
                    _atomic(cache / "state.json", {"records": result["records"], "publishedHash": published_hash, **result["sync"]})
            except (OSError, ValueError):
                result["sync"].update(state="unknown", error="coordination cache could not be saved")
            os.close(lock_fd)
    return result
