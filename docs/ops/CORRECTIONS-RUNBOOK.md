# Corrections runbook

What to do when someone says a record on transparencyincare.org is wrong, and how to take a bad
release off the site. The serious failure for this project is a wrong enforcement record shown
against a named provider or service, so this path is treated as urgent.

Status of this runbook (2026-12-22): written; the revert route of the rollback was rehearsed on a preview, the rest has not been run. The remaining gap is listed at the end.

## Who does what

- **Jim only:** reads and replies to mail at hello@transparencyincare.org, and contacts a regulator,
  provider, journalist or lawyer. (CLAUDE.md, hard stops.)
- **Agent:** checks the claim against the official record, saves evidence, prepares the change as
  a pull request with a preview link, merges it once the checks have passed, and drafts a reply
  for Jim to send.

## Response target

Answer within 48 hours of the email arriving (Jim, 2026-12-15). The site says so on
`/corrections` and in the About panel, so a change to the target changes both.

## 1. Record the claim (Jim, 5 minutes)

1. Do not reply with a view on the merits yet. Acknowledge receipt only.
2. Give the agent: the service approval number (`SE-`) or provider approval number (`PR-`), which
   action is disputed (date and type as shown on the site), and what the sender says is wrong.
   Do not paste names of individuals or the sender's personal details into the repository.

## 2. Check the claim against the official record (agent, same day)

1. Find the record on the site and its "Primary record" link. Note the register and its capture
   date in the About panel.
2. Open the regulator's live register for that record. If the collector cannot read the site
   (NSW, WA, TAS, Commonwealth), ask Jim to save the page or file from a browser.
3. Decide which case it is:
   - **A. Matching error.** The action is real but is attached to the wrong service or provider.
   - **B. Changed or removed at source.** The regulator has since altered or withdrawn the record.
   - **C. Parsing error.** The site shows a different type, date or wording from the register.
   - **D. Accurate.** The site shows what the register shows today.
   - **E. Reply, not a correction.** The provider accepts the record and wants its response noted.
4. Save the evidence with a script, never by hand:
   `python3 scrapers/save_consent_evidence.py --source correction --kind correction --input FILE --sender-role "ROLE"`.
   The full copy stays in gitignored `data/evidence/private/`. The committed record carries the
   date, the sender's role and a checksum of that copy: nothing the sender wrote, and not which
   record it is about (before 2026-12-22 the script would also have committed the sender's
   address, the subject and the wording, under the approval number; no correction had been
   saved). The fix itself is public and can name the approval number, as section 3 says.

## 3. Fix (agent prepares and merges)

- **A, matching error:** fix the join so the action no longer attaches, with a failing-first test
  naming the approval numbers. A change to what counts as a match needs Jim's approval before
  the PR is opened.
- **B, changed or removed at source:** take a fresh snapshot of the register with its collector
  (or a manual import of the browser-saved file) and rebuild with
  `python3 scrapers/reparse_offline.py` then `python3 scrapers/build_site_data.py`. The record
  changes or drops out because the source changed. Never edit files in `data/raw/`.
- **C, parsing error:** fix the parser with a failing-first test on the saved snapshot; rebuild.
- **D, accurate:** no change. Draft a reply for Jim that links the regulator's record and explains
  that the site shows what the register publishes.
- **E, reply:** not supported on the site yet. Log it for Jim; do not publish new wording about a
  named organisation without his sign-off.

If the record is wrong and cannot be fixed the same day, take it off the site first ("Withholding one record"
below) and fix the cause afterwards.

Every fix goes through the normal release: pull request, CI green including the site gate,
independent review, preview link and a 5-line summary, then the agent merges once the checks have passed. After the deploy, open
the live record and confirm the change. Add a line to the log in `BOARD.md`, and an entry to
`site/src/lib/corrections.ts`, which is the public list on `/corrections`. The entry never names
the service, the provider or a person.

## 4. Close (Jim)

Send the reply (the agent's draft is a starting point). Record the date answered in `BOARD.md`.

## Taking a bad release off the site

Use when a merge has put something wrong on the live site and a forward fix will take more than
a few minutes.

**Option 1, revert the merge (preferred; keeps git and the site in step).**
1. On GitHub, open the merged pull request and press **Revert**. This opens a new pull request.
   If a later change touched the same lines the revert conflicts (in the rehearsal of 2026-12-22
   it did, in `BOARD.md` and `docs/decisions.md` only). Then do it from a clone: on a new branch
   off `main` run `git revert -m 1 <merge commit>`, settle the conflicts, push the branch and
   open the pull request. The button itself was not tried in the rehearsal.
2. Wait for its checks, then merge it. Cloudflare Pages rebuilds `main`.
3. Check the live site shows the earlier state.

**Option 2, roll back in Cloudflare (fastest; use if GitHub or CI is the problem).**
1. Cloudflare dashboard, Workers and Pages, project `transparencyincare`, Deployments.
2. Find the last good production deployment, open its menu, choose **Rollback to this deployment**.
3. Check the live site. Then revert the merge on GitHub as in option 1, or the next merge or
   scheduled job will publish the bad change again.

Both scheduled jobs commit to `main`. If the bad change came from a job, disable that workflow
on GitHub (Actions, the workflow, **Disable workflow**) before rolling back.

## Withholding one record

Use while a disputed record is being checked or fixed. It removes the record from the site's
lists and counts; it does not change any saved register copy.

1. Find the record's `record_id` in `data/processed/enforcement-actions-all.csv` (search by the
   service approval number, then match the date and action type).
2. Add one line to `data/withheld-records.csv`: `record_id,withheld_on,reason`. The date is
   `YYYY-MM-DD`. The reason is a few plain words ("matching error under check") and never names
   a person. A line without a date or a reason stops the build.
3. Run `python3 scrapers/build_site_data.py`. It prints how many records were withheld and any
   listed id that matched nothing. A bad date or an id listed twice also stops the build. An id that matches nothing is either mistyped or no longer in
   the data: check which before going on.
4. Open a pull request. The About panel then states how many published actions are withheld. The
   site does not mark the service itself, because in a matching error the action is not that
   service's.
5. When the cause is fixed, delete the line in the same pull request as the fix. The list is
   for records under check only: a record that should stay off for good needs the fix (the join,
   the parser or a fresh register copy), because the site says these are withheld while a
   correction is checked. The list survives the daily and weekly rebuilds.

## Gaps (2026-12-12)

1. **Rollback half rehearsed.** Option 1 was rehearsed on 2026-12-22 on a preview, up to and not
   including the merge: 12 minutes 22 seconds from starting the revert to all checks green
   (`research/2026-12-22-rollback-rehearsal.md`). The merge, the publish after it and option 2
   have not been run; option 2 is Jim's, once, on a harmless deployment.
