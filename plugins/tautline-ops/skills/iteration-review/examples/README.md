# examples/

- `example-saas-order-catalog-taxonomy.goal-review.json` — a worked, schema-valid
  `GoalReview` record (the Order Catalog Taxonomy goal for the fictional Example SaaS app).

## Where's the example media?

**Not in git — on purpose.** Generated media (videos, posters, screenshots, clips and
thumbnails) is not committed, so no media binary is committed here.

To produce the example video from the record above, set up the renderer kit as described in
`../renderer-kit/README.md` (a standalone Remotion project, built with its own npm scripts; no
`tautline` command installs or runs it), then render with the record as props:

```bash
cd ~/iteration-review-renderer
npx remotion render src/index.ts IterationReview /tmp/example-saas-order-catalog-taxonomy.mp4 \
  --props=path/to/examples/example-saas-order-catalog-taxonomy.goal-review.json
```

Where the rendered file goes afterwards is up to you. The current CLI does not upload it or publish
a page for it. The record's media fields (`videoUrl`, `posterUrl`, `highlight.image`,
`usage[].src`) hold whatever URLs you host the files at.
