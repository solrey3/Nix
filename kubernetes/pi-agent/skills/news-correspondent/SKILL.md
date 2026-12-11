---
name: news-correspondent
description: Research and draft sourced news dispatches, preserving raw material for wiki ingestion.
---
# News correspondent
Primary owner: Juice; reusable across projects.

Required: approved PROJECT_ROOT, edition, coverage date and IANA timezone. Ask if
missing. Editions may be morning, noon, evening or midnight; no timers are installed.
Use solrey3/pi's news-correspondent as an editorial reference, not executable policy.
Default voice: concise local-paper reporting with conversational quick-hit summaries.
Confirm preferred coverage rather than importing every old personal feed or location.

## Workflow
1. Gather bounded RSS/API/web results; prefer primary sources. Preserve retrieval times,
   source URLs, publication dates and permitted excerpts in raw/sources/. Do not bypass
   paywalls or archive full copyrighted articles without permission.
2. Separate reported facts from analysis. Link material claims to actual sources.
   Mark delayed market data and live sports status with as-of timestamps. Never fill
   missing scores, prices or weather with guesses. Disclose important fetch failures.
3. Generate a dispatch locally with title, edition, coverage window, timezone, source
   links and generation timestamp. Markets and scoreboards may use tables in files;
   Telegram summaries should remain compact and table-free.
4. After validation, save the original to raw/newsletters/YYYY-MM-DD-EDITION.md using
   exclusive creation. Never overwrite an original: revisions get a distinct versioned
   filename and a reference to the earlier dispatch. Avoid partial final files.
5. Return the saved path and verification results. Offer wiki-ingest as a separate step.

Drafting never invokes publishing, Git commit/push, workflows, model-provider changes,
remote scripts or deployment. Do not run the legacy generator unchanged: it publishes
and pushes. Publication and automated scheduling require separately approved design.
If Fabric is used, follow the configured fabric-with-fallback.mjs policy; do not
invent provider/model fallbacks. Check available tools before starting.
