# Iteration-Review Release-Notes Page — prototype

A standalone, self-contained release-notes page for a completed goal/iteration. Built around the
fictional Example SaaS **Order Catalog Taxonomy** goal to show the shape.

**Status.** This is a hand-editable template and an example record. The `tautline` CLI does not
generate this page from a record, host it, or publish it; there is no `/iteration-review` route
or page generator in the current CLI.

## Open it

Open `template.html` in any browser (double-click it). No build, no server. The content is written
into the HTML. When it points at media URLs, the recap video or images play inline.

## What's here

| File | What it is |
|---|---|
| `template.html` | The self-contained page (inline CSS, no external deps except a Google Fonts link). |
| `data/counter-product-taxonomy.json` | The `IterationReview` record the page's content follows — note the **`technical`** section alongside the non-technical content. |

## Page structure

Hero → embedded video → **What's new** (non-technical, user-facing value) →
**Technical appendix** (collapsible technical detail) → **What's next** → outro.

## Notes / design intent

- **One record → two outputs.** The same `IterationReview` record drives the
  video (non-technical) and this page (non-technical + technical). Here the
  content is inlined in the HTML; nothing in the CLI templates the page from the JSON.
- **No generated media in git.** Videos, screenshots, posters, clips, and
  thumbnails are git-ignored on purpose. Host them wherever you like and point the page at their
  URLs (`videoUrl`, `posterUrl`, `highlight.image`, `usage[].src`); git holds only the record
  and page source.
- **CSS animation here is fine** (this is a real web page) — unlike the Remotion
  video, where CSS animation is forbidden.

Design notes live in this README and the adjacent `../DATA-CONTRACT.md`.
