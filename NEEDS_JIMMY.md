# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work. Max 7 items.

1. **Approve one matching rule (1 min).** A printed approval number is accepted today even when
   nothing else fits. That put five actions on the wrong services. Proposed rule: do not match by
   number if the service is in another state, or if the name, provider and postcode printed beside
   the number all disagree. It affects only those five records, which are withheld meanwhile. Reply
   "match rule ok".
2. **Refresh path for NSW, WA and TAS (10 min).** Their sites refuse automated reading. For each:
   (a) you email the regulator for permission or a feed, or (b) you save the files from a browser
   on a set cadence and I add a manual import. WA also has (c) remove WA until permission is
   held. Reply for example "NSW b, WA a, TAS b".
3. **Commonwealth register, monthly (5 min).** In a browser, save the current and past
   enforcement register pages from education.gov.au, then run
   `python3 scrapers/parse_cth_ccs_enforcement.py --current-file F --past-file G`. Held copy:
   2026-10-29.
4. **Back up the local-only files (10 min).** Git does not hold `data/evidence/private/` (the
   ACECQA letter), `.env` (ABN Lookup GUID) or `data/raw/abr-lookup/`. Copy them somewhere of
   your choosing. Also save the written legal advice:
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.
5. **Merge #36 (1 min).** The key you set on 2026-12-13 is in place. #36 points both scheduled
   jobs at it. Once it is merged the agent runs the daily job, confirms it pushed with the key,
   then switches on the rule that refuses any change to `main` unless the tests and the site
   gate pass. Reversible: delete the rule. Reply "merge 36".
6. **Two quick replies (5 min).** "defaults ok" confirms: no commercial features, no risk scores
   or rankings, no naming of individuals, accessibility target WCAG 2.1 AA. "VIC flag" raises a
   page Victoria removes in the weekly issue as South Australia does; "VIC quiet" leaves it.
