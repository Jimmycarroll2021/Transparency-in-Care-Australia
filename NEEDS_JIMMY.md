# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work. Max 7 items.

1. **Finish removing your address from the public repo (10 min).** You said "rewrite history"
   on 2026-12-18. (a) Run `bash /mnt/ai/tica-rewrite/prepare.sh` in a terminal and paste the
   output to the agent; it builds a cleaned copy and pushes nothing. (b) Run the push command the
   agent gives you after checking it. (c) In GitHub, Settings, Emails: tick "Keep my email
   addresses private" and "Block command line pushes that expose my email". (d) Ask GitHub
   Support to purge the old commits, which stay reachable through old pull requests until then.
2. **Keep the monthly Gemini task running; fix its two gaps (10 min).** NSW arrived on
   2026-12-18 and is imported, and so did WA (64 pages, 948 actions). The Commonwealth pages
   refuse Gemini too (403), so that register stays a hand save. After each monthly run, say
   "import" on the same day and the agent imports NSW and WA as a pull request.
3. **Send the three access requests (5 min).** Short versions are in the chat of 2026-12-18
   (WA, NSW, Commonwealth). Check the Commonwealth address on the register page first. Delete the
   three long drafts in Gmail. Save any reply with `scrapers/save_consent_evidence.py`.
4. **Back up the local-only files (10 min).** Git does not hold `data/evidence/private/` (the
   ACECQA letter), `.env` (ABN Lookup GUID) or `data/raw/abr-lookup/`. Copy them somewhere of
   your choosing. Also save the written legal advice:
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.

5. **Two quick replies (5 min).** "defaults ok" confirms: no commercial features, no risk scores
   or rankings, no naming of individuals, accessibility target WCAG 2.1 AA. "VIC flag" raises a
   page Victoria removes in the weekly issue as South Australia does; "VIC quiet" leaves it.
