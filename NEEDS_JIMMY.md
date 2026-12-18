# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work. Max 7 items.

1. **Finish removing your address from the public repo (10 min).** You said "rewrite history"
   on 2026-12-18. (a) Run `bash /mnt/ai/tica-rewrite/prepare.sh` in a terminal and paste the
   output to the agent; it builds a cleaned copy and pushes nothing. (b) Run the push command the
   agent gives you after checking it. (c) In GitHub, Settings, Emails: tick "Keep my email
   addresses private" and "Block command line pushes that expose my email". (d) Ask GitHub
   Support to purge the old commits, which stay reachable through old pull requests until then.
2. **Set up the monthly Gemini task (10 min).** You chose a scheduled Gemini task that saves the
   Commonwealth, NSW and WA registers into your Drive folder "Transparency in Care". The prompt
   is in the chat of 2026-12-18. When the first files land, say "import". WA will probably come
   back partial and is then not used; the fallback is asking the WA regulator for permission.
3. **Merge the method-page wording before the first NSW or WA import goes live (1 min).** The
   page says those two are held back because their sites refuse automated readers. The agent
   puts up the new wording with the first import.
4. **Back up the local-only files (10 min).** Git does not hold `data/evidence/private/` (the
   ACECQA letter), `.env` (ABN Lookup GUID) or `data/raw/abr-lookup/`. Copy them somewhere of
   your choosing. Also save the written legal advice:
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.

5. **Two quick replies (5 min).** "defaults ok" confirms: no commercial features, no risk scores
   or rankings, no naming of individuals, accessibility target WCAG 2.1 AA. "VIC flag" raises a
   page Victoria removes in the weekly issue as South Australia does; "VIC quiet" leaves it.
