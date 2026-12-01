# Checkout update channels

Checkout installations support two channels:

| Channel | Upstream branch | Default |
|---|---|---|
| `stable` | `main` | Yes |
| `experimental` | `experimental` | Explicit opt-in |

The checkout's remote must publish the selected branch. Experimental follows commits,
including commits that keep the same version number. Missing branches produce an error;
the updater never substitutes another branch.

Save the channel when installing or reinstalling the checkout CLI:

```bash
bin/tautline install-cli --channel experimental
```

This persists `TAUTLINE_METHODOLOGY_CHANNEL=experimental` (and its legacy alias) in
`~/.config/tautline/tautline.env`. A reinstall without `--channel` preserves that choice.
To change an existing installation without reinstalling or resetting its trust settings,
edit that export in the config file. Set both aliases to the same value if both are present.
Ordinary launcher syncs read the saved channel even without a project target.

For a single sync, use:

```bash
tautline sync-methodology --channel experimental
```

This flag does not persist a channel change. Selection precedence is the explicit flag,
an explicitly selected channel in the target framework pin, then the machine channel.
Projects with no channel choice inherit the machine setting, including lean projects. Machine settings resolve from live
`TAUTLINE_METHODOLOGY_CHANNEL` (legacy `MINERVIT_` alias also supported), then the installed
config file, then stable. A shared installation has one current checkout/snapshot;
use a consistent machine channel across its projects to avoid switching back and forth.

Channel selection keeps the existing trust policy. `install-cli` defaults to `pinned`,
which holds new commits until they are trusted. For unattended advancement from a trusted
remote, deliberately choose the existing `warn` policy:

```bash
bin/tautline install-cli --channel experimental --update-policy warn
```

`warn` allows updates without commit verification and prints a warning. Signed and pinned
installations retain their verification rules on both channels. Channel selection never
turns those checks off. Reinstalling without `--update-policy` restores the pinned default.

No `--allow-non-main` bypass is needed for an experimental checkout. Existing rescue behavior
preserves local work and restores the selected release branch. Running from inside the
methodology checkout still requires an explicit rescue request before switching branches;
maintainer mode still suspends automatic updates. Launcher freshness is channel-specific,
so a recent stable sync cannot suppress an experimental sync.

To return to stable, set the saved channel to `stable`, then run `tautline sync-methodology`
from an adopter project. Existing sessions keep their pinned snapshot until the next launch.

Package installations remain managed by pip/pipx (`pipx upgrade tautline`); selecting a
checkout channel does not turn a published wheel into an experimental checkout. This feature
does not publish an experimental branch to a remote that lacks one.
