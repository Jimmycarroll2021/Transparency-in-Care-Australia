# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work. Max 7 items.

1. **Your Gmail address in the public repo (2 min to decide).** It is the author address on 172
   commits and sits in 192 saved register files (the old contact line). New commits and new
   files no longer carry it. Taking it out means rewriting the whole history of the public repo
   and force-pushing `main`: every commit id changes, open pull requests must be rebuilt, the
   saved register files stop being byte-for-byte what was fetched (their contact line changes),
   and GitHub keeps old copies until its support purges them. Anyone who already copied the repo
   keeps it. Reply "rewrite history" to go ahead (the agent then needs the force-push guard
   lifted for that one job), or "leave it".
2. **Refresh path for NSW and WA (10 min).** Their sites refuse automated reading. For each:
   (a) you email the regulator for permission or a feed, or (b) you save the files from a browser
   on a set cadence and I add a manual import. WA also has (c) remove WA until permission is
   held. Reply for example "NSW b, WA a".
3. **Commonwealth register, monthly (5 min).** In a browser, save the current and past
   enforcement register pages from education.gov.au, then run
   `python3 scrapers/parse_cth_ccs_enforcement.py --current-file F --past-file G`. Held copy:
   2026-10-29.
4. **Back up the local-only files (10 min).** Git does not hold `data/evidence/private/` (the
   ACECQA letter), `.env` (ABN Lookup GUID) or `data/raw/abr-lookup/`. Copy them somewhere of
   your choosing. Also save the written legal advice:
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.

5. **Two quick replies (5 min).** "defaults ok" confirms: no commercial features, no risk scores
   or rankings, no naming of individuals, accessibility target WCAG 2.1 AA. "VIC flag" raises a
   page Victoria removes in the weekly issue as South Australia does; "VIC quiet" leaves it.
