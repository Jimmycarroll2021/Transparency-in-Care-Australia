# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work.

1. **NSW register access (10 min).** www.nsw.gov.au robots.txt disallows the folder holding the
   register's PDFs, so NSW is frozen at its 2026-10-29 copies and one listed action may since have
   been removed by NSW. Decide: (a) you email the NSW regulator asking for permission or a feed, or
   (b) you save the PDFs from a browser each quarter and I add a manual import. Reply "NSW a" or
   "NSW b".
2. **WA register access and the data already held (10 min).** The register's rows come from a
   Caspio host whose robots.txt disallows everything. The 946 WA actions on the site were read
   through it before the check existed. Decide: (a) you email the WA regulator for permission and
   keep the data meanwhile, (b) keep the data and stop refreshing, or (c) remove WA until
   permission is held. Reply "WA a", "WA b" or "WA c".
3. **Legal advice on file (5 min).** CLAUDE.md records that the legal review is done, but the
   written advice is not saved in the evidence folder. Save it as a file and run
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.
4. **Commonwealth register, monthly (5 min).** education.gov.au drops non-browser clients. In a
   browser, save the current and past enforcement register pages, then run
   `python3 scrapers/parse_cth_ccs_enforcement.py --current-file F --past-file G`. The held copy
   is from 2026-10-29.
5. **Tasmania (5 min).** The register answers 403 to the collector, so Tasmania is frozen at
   2026-10-29. Same choice as NSW: ask the regulator, or browser saves and a manual import. Reply
   "TAS a" or "TAS b".
6. **Old settings rules (1 min).** `.claude/settings.json` still has earlier `ask` rules (git
   push, pip install, npm install) and `defaultMode`. They do nothing in bypass mode. Say "remove
   them" if you want them gone.
7. **Victoria: pages the regulator removes (2 min).** When Victoria's index stops listing a page
   we hold, the site keeps showing its actions and only the provenance file says so. South
   Australia raises it in the weekly issue instead. Reply "VIC flag" to have Victoria raised each
   week too, or "VIC quiet" to keep it as it is.
