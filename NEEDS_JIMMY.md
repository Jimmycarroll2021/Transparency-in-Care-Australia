# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work. Max 7 items.

1. **Push the rewritten history (10 min).** The cleaned copy is built and checked: 351 commits
   before and after, none carry the address, only the 192 saved request records changed.
   (a) GitHub, Settings, Rules: switch the ruleset on `main` to Disabled. (b) Run
   `bash /mnt/ai/tica-rewrite/push.sh` and type REWRITE when asked; it stops by itself if `main`
   has moved or a pull request is open. (c) Switch the ruleset back to Active and tell the agent
   "history pushed". (d) Settings, Emails: tick "Keep my email addresses private" and "Block
   command line pushes that expose my email". (e) Ask GitHub Support to purge the old commits,
   which stay reachable through old pull requests until then.
2. **Send the emails (15 min).** Drafts are in Gmail with no recipient, and in
   `/mnt/ai/tica-intake/outreach/READY-TO-SEND.md`: the three access requests (WA, NSW,
   Commonwealth), then Four Corners, The Parenthood and the wider list. Attach
   `docs/media-brief.md` to Four Corners. Delete the three long drafts of 2026-12-18. Send the
   OpenAustralia one only after item 1. Save any regulator reply with
   `scrapers/save_consent_evidence.py`.
3. **Save the Commonwealth register by hand (5 min).** It is the copy of 2026-10-29. The
   department's site refuses every automated reader and publishes no download or feed, so this
   one needs your browser. Save the page as before and say "import Commonwealth".
4. **Keep the monthly Gemini task running.** After each run say "import" the same day and the
   agent imports NSW and WA.
5. **Back up the local-only files (10 min).** Git does not hold `data/evidence/private/` (the
   ACECQA letter), `.env` (ABN Lookup GUID) or `data/raw/abr-lookup/`. Copy them somewhere of
   your choosing. Also save the written legal advice:
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.
6. **Say "publish ACT" when the agent reports the ACT register ready.** A new register puts new
   named findings on the site, which is yours to release.
7. **Rehearse the rollback once (15 min)** on a harmless deployment; it is a manual production
   deployment, so it is yours. Also yours when you have time: the Commonwealth 10-row
   matching-rule proposal.
