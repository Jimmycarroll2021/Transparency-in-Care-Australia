# Site

A node map of every approved service on the National Registers, with the enforcement actions
regulators have published about it. Look and feel follow the FAIRas site (Buyer-Reality repo).

Live at https://transparencyincare.org (Cloudflare Pages). The owner stated on 2026-12-08 that the
legal review is done and approved.

- Data: `python3 scrapers/fetch_abs_boundaries.py` then `python3 scrapers/build_site_data.py`
  (from the repository root) write `public/data/`.
- Run: `npm install && npm run dev`, then open http://localhost:3000.
- Static build: `npm run build` writes `out/`, which any static host can serve.
- Deploy: `npm run build`, then `npx wrangler pages deploy out --project-name transparencyincare`.
