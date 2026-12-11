# Progress

## Status (2026-12-11)
- Live: transparencyincare.org, last deploy 2026-12-10 from `main` (0a9aff5, ratings as at 2026-12-10); checked live after deploy.
- Gates: tests, lint, ledger and hook tests pass on `main`. Browser check, link check, containment test and reviewer step are not automated yet.
- Merged: #23 collector safety and clearer site, #24 action-type labels (live), operating mode and hard-stops hook.
- Waiting on Jimmy: see NEEDS_JIMMY.md (NSW and WA access, Commonwealth browser save, legal advice on file).
- Next: bring #26 (collector round two) through the gates and merge it.

## Log
- 2026-12-11: Operating mode installed in CLAUDE.md; `.claude/hooks/hard-stops.sh` registered and tested (51 hook tests).
- 2026-12-11: #26 opened as a draft: QLD, VIC, SA, TAS and Commonwealth collectors fail closed. Code and tests only.
- 2026-12-10: #24 merged and rebuilt; corrected labels confirmed on the live site.
- 2026-12-10: Weekly job ran end to end on `main`; issue #25 lists the registers it could not refresh (NSW, WA, TAS, CTH).
