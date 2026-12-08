# Site: private prototype

A node map of every approved service on the National Registers, with the enforcement actions
regulators have published about it. Look and feel follow the FAIRas site (Buyer-Reality repo).

**Not for publication.** No deployment until the Phase 5 legal review is complete (`CLAUDE.md`).
The page is marked noindex.

- Data: `python3 scrapers/fetch_abs_boundaries.py` then `python3 scrapers/build_site_data.py`
  (from the repository root) write `public/data/`.
- Run: `npm install && npm run dev`, then open http://localhost:3000.
- Static build: `npm run build` writes `out/`, which any static host can serve.

Before any launch: run `/source-check`, confirm the corrections and right-of-reply process, decide on
SA (all rights reserved) and on name-only matches, and complete the legal review.
