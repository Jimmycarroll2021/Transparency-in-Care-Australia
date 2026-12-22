# Needs Jimmy

One list, highest risk first. Nothing here blocks other work. Max 7 items.

Received 2026-12-22: "last checked yes", "about page yes", "show 10 rows", "publish ACT", the rollback rehearsal and the email figures. All done (`docs/decisions.md`), the history push included: you pushed the rewritten history on 2026-12-22 (13:10 UTC), and what is left of that job is item 1. Two questions from that work, neither blocking anything. (1) The seventh Commonwealth row that matched a provider (record `18a70ac1526784f7`) is held: the register prints one provider name, and the ABN it prints belongs on the ABR to an organisation with another name, which is a provider on the National Registers. Say "join the seventh row" to show the action against that provider, or leave it held. (2) CECA, the ACT regulator, has not been told that its register is shown here; telling it is contact, so it is yours. Say "draft CECA note" for a draft to send.

1. **Finish the address removal on GitHub (10 min).** Why: you pushed the rewritten history on
   2026-12-22 (13:10 UTC). Three owner steps finish the job, and the agent can do none of them.
   Next step: (a) GitHub, Settings, Emails: tick "Keep my email addresses private" and "Block
   command line pushes that expose my email" (the agent cannot read these settings; merges made
   on GitHub since November already use the no-reply address); (b) send GitHub Support the
   clean-up request that follows a history push (the agent has the wording); (c) replace any
   other copy of the repo made before the push (another computer, a cloud session) with a fresh
   clone, and never push from the old one. The copy on gpu-box is already on the new history.
   Safe meanwhile: all other work.
2. **Save the Commonwealth register by hand (5 min).** Why: the site shows the copy of
   2026-10-29, the oldest register on it. The department's site refuses every automated reader
   and publishes no download or feed. Next step: save both register pages from your browser as
   before and say "import Commonwealth". Safe meanwhile: the site labels the copy's date.
3. **Keep a second copy of the private files (5 min).** Why: the ABN Lookup key and the ACECQA
   letter were recovered from your mailbox on 2026-12-22. The key is in `.env`, and a copy of
   both is in a private backup folder on gpu-box (readable by you only; the agent tells you
   where), which is on the same disk as the project. The letter's paragraphs equal the committed record word for word, but the lost
   private file could not be rebuilt byte for byte, so the checksum in `data/evidence/` has no
   local file behind it; the original is in your mailbox. No written legal advice was found in
   the mailbox. The ABR cache was rebuilt and `python3 scrapers/abn_lookup.py` rebuilds it again.
   Next step: copy the backup folder to a second place of your choosing. If written legal advice
   exists, keep it with the private files and say "record legal advice". Do not save it with the
   evidence script: for a permission reply that script commits the wording, which would put the
   advice in the public repository (found in the review of 2026-12-22; nothing was saved). The
   agent then proposes a record that says the advice exists without its wording.
   Safe meanwhile: the committed record of the permission in `data/evidence/` is unaffected.
4. **Decide what the privacy page says about analytics (5 min).** Why: you asked for the page to
   say the site has no analytics, and that is not true today: Cloudflare adds its Web Analytics
   script to every live page (seen in a browser on 2026-12-22; no cookie is set). The new
   `/privacy` page says so plainly. Next step, either: leave it as it is; or turn Web Analytics
   off for the site in the Cloudflare dashboard and say "analytics off", and the agent checks the
   live pages and changes the page to say it runs no analytics. One more wording call on the same
   page: it speaks of the site only. The README already says the saved register copies in the
   public repository can contain names as printed; say "add the repository sentence" to have the
   privacy page say that too. Safe meanwhile: everything on the page is true as written.
5. **Rehearse the Cloudflare rollback once (10 min).** Why: the revert route (option 1 of
   `docs/ops/CORRECTIONS-RUNBOOK.md`) was rehearsed on a preview on 2026-12-22 and took about
   12 minutes to green checks; the dashboard route (option 2) changes production, so it is yours
   and has never been run. Next step: follow option 2 on a harmless deployment.
6. **Send the emails (20 min).** Why: the launch and the three access requests. The history push this waited on
   is done; item 1 (b) is still worth doing first, because the brief prints the repo link and the OpenAustralia email says the code is public. Eleven drafts
   are in Gmail without recipients; the text is also kept in
   `/mnt/ai/tica-intake/outreach/READY-TO-SEND.md`. Next step: add each address and send, in
   this order: the three access requests (WA, NSW, Commonwealth; check the Commonwealth address
   on the register page), Four Corners with `docs/media-brief.md` attached, The Parenthood, then
   the rest. Check the figures against the method page on the day. The Gmail drafts and the text file were brought to the build of 2026-12-22 that day (2,458 actions, 17,901 mapped services, eight registers, the Northern Territory the only gap): eight drafts changed in place, no recipient added, nothing sent. The Canberra email is reworded because the ACT is now on the site, so read it before sending. Two drafts say corrections "are answered within 48 hours"; the site says "We aim to answer within 48 hours". The three long drafts of 2026-12-18 did not come up in a search of the drafts on 2026-12-22; delete them if they are still there. Save any regulator reply with
   `scrapers/save_consent_evidence.py`.
7. **Keep the monthly saved-files task running (2 min a month).** Why: until a regulator answers
   an access request, it is the only route to the NSW and WA registers. Next step: after each monthly run say "import" the same day and the
   agent imports both as a pull request.
