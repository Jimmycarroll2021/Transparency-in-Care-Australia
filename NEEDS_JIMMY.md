# Needs Jimmy

One list, highest risk first. Nothing here blocks other work. Max 7 items.

Received 2026-12-22: all four decisions in item 7 ("last checked yes", "about page yes", "show 10 rows", "publish ACT"). "show 10 rows" is done for nine of the ten rows; the rest are in work, in the order on the board under "Now". One question from it: the seventh row that matched a provider (record `18a70ac1526784f7`) is held. The Commonwealth register prints one provider name; the ABN it prints belongs on the ABR to an organisation with another name, which is a provider on the National Registers. Say "join the seventh row" to show the action against that provider, or leave it held (`docs/decisions.md`, 2026-12-22). Item 7 stays below only until pull request 63 is merged, because that pull request edits the same lines.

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
   You answered the open question about the rewritten copy on 2026-12-22 and asked for this push
   to come last, after every pull request is merged; the agent applies the answer when it
   rebuilds the copy and tells you when it is ready.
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
   exists, save it as a text file and say "record legal advice"; the agent records it with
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
   the rest. Check the figures against the method page on the day. The Gmail drafts said 2,429 actions when last read; the site has said 2,432 since the Commonwealth joins of 2026-12-22, and the text file says 2,432 in the four emails that print the figure. You asked for the Gmail drafts to be updated once the counts settle (the ACT release will change them again); the agent does that then and sends nothing. Delete the three long drafts of 2026-12-18. Save any regulator reply with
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
