# Needs Jimmy

One list, highest risk first. Nothing here blocks other work. Max 7 items.

1. **Push the rewritten history (15 min).** Why: your address is still in the public repo's
   commit history. The live method page and the journalist brief both link to the repo, so
   launch traffic will land on that history. Next step: say
   "ready to push"; the agent rebuilds the cleaned copy against the current `main` (every merge
   makes the copy stale) and confirms its six checks. Then (a) GitHub, Settings, Rules: switch
   the ruleset on `main` to Disabled; (b) run `bash /mnt/ai/tica-rewrite/push.sh` and type
   REWRITE when asked (it stops by itself if `main` has moved or a pull request is open);
   (c) switch the ruleset back to Active and say "history pushed"; (d) Settings, Emails: tick
   "Keep my email addresses private" and "Block command line pushes that expose my email";
   (e) ask GitHub Support to purge the old commits, which stay reachable through old pull
   requests until then. Pull request 63 (item 7d) is open, and the script refuses to run while
   any pull request is open. Either settle 7(d) first, so that 63 is merged or closed, or close
   63 just before step (b) and say so with "history pushed": the script pushes the rewritten
   `act-register-1222` branch with the rest, and the agent then opens the pull request again
   from that branch, as a new one if GitHub will not reopen the old one after the rewrite.
   Before you say "ready to push", ask the agent for the one open question about the rewritten
   copy (2026-12-22); it is kept in a private note beside the script, not in this public file.
   Safe meanwhile: all other work.
2. **Save the Commonwealth register by hand (5 min).** Why: the site shows the copy of
   2026-10-29, the oldest register on it. The department's site refuses every automated reader
   and publishes no download or feed. Next step: save both register pages from your browser as
   before and say "import Commonwealth". Safe meanwhile: the site labels the copy's date.
3. **Find and back up the local-only files (15 min).** Why: git does not hold
   `data/evidence/private/` (the ACECQA letter), `.env` (ABN Lookup GUID) or
   `data/raw/abr-lookup/`, and none of the three is in the project folder on gpu-box (checked
   2026-12-22). The handover says the ABR cache was not carried over and the GUID is in the ABR
   email to you. Next step: find the ACECQA letter (your email, or the machine the project
   started on) and keep copies in two places of your choosing; do the same for the written legal
   advice, then record it with
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.
   Safe meanwhile: the committed record of the permission in `data/evidence/` is unaffected.
4. **Rehearse the rollback once (15 min).** Why: it is an open Track 1 gate before the media
   launch and is a manual production deployment, so it is yours. Next step: follow
   `docs/ops/CORRECTIONS-RUNBOOK.md` on a harmless deployment.
5. **Send the emails (20 min).** Why: the launch and the three access requests. Best after item 1:
   the brief prints the repo link and the OpenAustralia email says the code is public. Eleven drafts
   are in Gmail without recipients; the text is also kept in
   `/mnt/ai/tica-intake/outreach/READY-TO-SEND.md`. Next step: add each address and send, in
   this order: the three access requests (WA, NSW, Commonwealth; check the Commonwealth address
   on the register page), Four Corners with `docs/media-brief.md` attached, The Parenthood, then
   the rest. Check the figures against the method page on the day. The Gmail drafts said 2,429 actions when last read; the site has said 2,431 since 2026-12-22. The text file was brought to 2,431 on 2026-12-22 in the four emails that print the figure; the Gmail drafts were not touched, so change the figure in those four as you send them. Delete the three long drafts of 2026-12-18. Save any regulator reply with
   `scrapers/save_consent_evidence.py`.
6. **Keep the monthly saved-files task running (2 min a month).** Why: until a regulator answers
   an access request, it is the only route to the NSW and WA registers. Next step: after each monthly run say "import" the same day and the
   agent imports both as a pull request.
7. **Four decisions (5 min).** Reply with the words. (a) "last checked yes" or "no": show when
   the ratings register was last checked, not only when it last changed (it has read 2026-12-16
   for days although it is checked daily). It needs a change to the daily job, which is yours to
   approve. (b) "about page yes" or "no": `/about` and `/privacy` do not exist on the site, and a
   journalist or parent will look for who runs it and what it keeps; the agent would draft the
   wording for your approval. (c) "show 10 rows": ten Commonwealth rows lose their join on
   automated rebuilds, because the business names needed to restore them come from the ABR
   lookup cache, which is not in the repo and was not carried over to this machine. The board
   holds a proposal for them that waits for your approval; the agent writes it up with its
   evidence for you to decide. (d) "publish ACT": the ACT regulator's register can now be
   collected (pull request 63, open and held; it publishes nothing by itself). On your word the
   agent merges it and prepares the release: the first capture, the weekly job, the site wording
   and the preview audit. It would put up to 37 ACT actions on the site, new named findings, and
   commit the regulator's pages as saved, with every name on them, as the other registers'
   saved pages are. Two things to settle with it. The four suspensions state their period only
   in text the collector does not read, so an ended suspension would show no end date. And the
   ACT licence needs a credit; proposed wording, yours to change: "ACT entries: © Australian
   Capital Territory, used under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). This
   site sorts each entry into its own categories and withholds some text."
