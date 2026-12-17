# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work. Max 7 items.

1. **Merge the number-match rule, #41 (1 min).** You approved the rule on 2026-12-17. It changes
   exactly the five records already withheld and nothing else on the site. Reply "merge 41".
2. **Merge Tasmania, #43 (1 min).** The Tasmanian page answered again. It adds three actions the
   regulator published since October, each on a Tasmanian service by its printed number. Reply
   "merge 43".
3. **Merge the site gate in the jobs, #42 (1 min).** The daily and weekly jobs then build and
   browser-check the site before they publish. Reply "merge 42".
4. **Your Gmail address in the public repo (2 min to decide).** It is the author address on 172
   commits and sits in 192 saved register files (the old contact line). New commits and new
   files no longer carry it. Taking it out means rewriting the whole history of the public repo
   and force-pushing `main`: every commit id changes, open pull requests must be rebuilt, the
   saved register files stop being byte-for-byte what was fetched (their contact line changes),
   and GitHub keeps old copies until its support purges them. Anyone who already copied the repo
   keeps it. Reply "rewrite history" to go ahead (the agent then needs the force-push guard
   lifted for that one job), or "leave it".
5. **Refresh path for NSW and WA (10 min).** Their sites refuse automated reading. For each:
   (a) you email the regulator for permission or a feed, or (b) you save the files from a browser
   on a set cadence and I add a manual import. WA also has (c) remove WA until permission is
   held. Reply for example "NSW b, WA a".
6. **Commonwealth register, monthly (5 min).** In a browser, save the current and past
   enforcement register pages from education.gov.au, then run
   `python3 scrapers/parse_cth_ccs_enforcement.py --current-file F --past-file G`. Held copy:
   2026-10-29.
7. **Back up the local-only files (10 min).** Git does not hold `data/evidence/private/` (the
   ACECQA letter), `.env` (ABN Lookup GUID) or `data/raw/abr-lookup/`. Copy them somewhere of
   your choosing. Also save the written legal advice:
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.

Parked (the list holds seven): "defaults ok" (no commercial features, no risk scores or rankings,
no naming of individuals, WCAG 2.1 AA) and "VIC flag" or "VIC quiet" (whether the weekly issue
raises a page Victoria removes).
