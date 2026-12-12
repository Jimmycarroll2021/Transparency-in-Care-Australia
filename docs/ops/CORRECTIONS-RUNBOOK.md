# Corrections runbook

What to do when someone says a record on transparencyincare.org is wrong, and how to take a bad
release off the site. The serious failure for this project is a wrong enforcement record shown
against a named provider or service, so this path is treated as urgent.

Status of this runbook (2026-12-12): written, not yet rehearsed. The two gaps are listed at the end.

## Who does what

- **Jim only:** reads and replies to mail at hello@transparencyincare.org, contacts a regulator,
  provider, journalist or lawyer, and merges to `main`. (CLAUDE.md, hard stops.)
- **Agent:** checks the claim against the official record, saves evidence, prepares the change as
  a pull request with a preview link, and drafts a reply for Jim to send.

## Response target

Not set yet (NEEDS_JIMMY.md item 2). Until it is: acknowledge within 2 working days.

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
   `python3 scrapers/save_consent_evidence.py --source correction-<SE or PR number> --input FILE --sender-role "ROLE"`.
   The full copy stays in gitignored `data/evidence/private/`; the committed record carries no
   personal details.

## 3. Fix (agent prepares, Jim merges)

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

If the record is wrong and cannot be fixed the same day, take it off the site first (gap 1 below)
and fix the cause afterwards.

Every fix goes through the normal release: pull request, CI green including the site gate,
independent review, preview link and a 5-line summary to Jim, Jim merges. After the deploy, open
the live record and confirm the change. Add a line to the log in `BOARD.md`.

## 4. Close (Jim)

Send the reply (the agent's draft is a starting point). Record the date answered in `BOARD.md`.

## Taking a bad release off the site

Use when a merge has put something wrong on the live site and a forward fix will take more than
a few minutes.

**Option 1, revert the merge (preferred; keeps git and the site in step).**
1. On GitHub, open the merged pull request and press **Revert**. This opens a new pull request.
2. Wait for its checks, then merge it. Cloudflare Pages rebuilds `main`.
3. Check the live site shows the earlier state.

**Option 2, roll back in Cloudflare (fastest; use if GitHub or CI is the problem).**
1. Cloudflare dashboard, Workers and Pages, project `transparencyincare`, Deployments.
2. Find the last good production deployment, open its menu, choose **Rollback to this deployment**.
3. Check the live site. Then revert the merge on GitHub as in option 1, or the next merge or
   scheduled job will publish the bad change again.

Both scheduled jobs commit to `main`. If the bad change came from a job, disable that workflow
on GitHub (Actions, the workflow, **Disable workflow**) before rolling back.

## Gaps (2026-12-12)

1. **No way to withhold one record.** The site shows whatever the pipeline produces; there is no
   list of withheld record ids. For a frozen register (NSW, WA, TAS, Commonwealth) a record the
   regulator has removed stays on the site until a fresh copy is imported. Carded on `BOARD.md`.
2. **Rollback not rehearsed.** Neither option has been run on this project. Timings are
   estimates until Jim rehearses option 2 once on a harmless deployment.
