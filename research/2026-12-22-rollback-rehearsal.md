# Rollback rehearsal, 2026-12-22

Option 1 of `docs/ops/CORRECTIONS-RUNBOOK.md` ("Taking a bad release off the site"), rehearsed up to
but not including the merge, on a Cloudflare Pages preview. Production was not changed.

Done by one worker agent (Opus 5.6) in its own worktree; the coordinating agent read the pull request, the preview and the times afterwards and did not repeat the run.

## Verdict

Option 1 works for the newest release, with one catch: the revert did not apply cleanly. It took
12 min 22 s from starting the revert to all checks green, with the preview already verified. The
time from merge to a changed live site was not measured, and option 2 was not run.

## What was reverted

Pull request #67, the ACT register release: merge commit 734bdf7105af6bc56b9b157c95abcdb8a6fa8436,
reverted with `git revert -m 1` on top of `main` at 1b25d16. Revert commit 4a26c1f, branch
`rollback-rehearsal-1222`, draft pull request #69, closed unmerged.

## Finding: the revert conflicts today

- `git revert` stopped on two files: `BOARD.md` (two places) and `docs/decisions.md` (one place).
  No code, data, test or site file conflicted.
- Cause: #68, the board follow-up to the release, edited the same lines. A release followed by a
  board commit is the usual pattern here, so this is likely to happen again.
- Resolved by taking the pre-release text of both files. The whole tree then equals the commit
  before the release (4bb4a13) with no difference.
- That choice also removes the board's log of the release and the decision entry recording the
  owner's approval. In a real rollback the current text of both files would probably be kept and a
  line added. That variant was not tested.
- The conflict took 39 seconds here, scripted. For a person, 5 to 10 minutes is an estimate, not a
  measurement.
- Runbook step 1 says to press **Revert** on GitHub. The button was not tried. Expect it to
  refuse while these conflicts exist, so the runbook needs the command-line route as well.

## The statement in docs/decisions.md ("Reverse it")

- Holds: the tables and site data return to their earlier state; the collector leaves the weekly job
  and the rebuild; the New South Wales suspension periods go; the crawl-delay change of #63 stays.
  All follow from the tree being identical to 4bb4a13.
- Holds: the restored gate test fails if the ACT table is left in the tree. Tested in a scratch
  copy: 127 passed without the table; 1 failed and 126 passed with it. The same test with a leftover
  ACT capture was not run.
- Does not hold: "It holds as written until either scheduled job next rebuilds the data". It
  already conflicts, in the two record files above.

## Times (UTC, 2026-12-22)

| Step | Time | From start |
|---|---|---|
| Revert started, conflict reported | 11:20:33 | 0:00 |
| Conflict resolved, revert committed | 11:21:12 | 0:39 |
| Local site install, type check and build passed | 11:21:19 | 0:46 |
| Local fixed check passed | 11:24:23 | 3:50 |
| Branch pushed | 11:24:31 | 3:58 |
| Draft pull request opened | 11:24:41 | 4:08 |
| Cloudflare preview ready | 11:25:19 | 4:46 |
| Preview verified | 11:25:50 | 5:17 |
| `site` green (both runs) | 11:26:02 | 5:29 |
| `checks` green (both runs) | 11:32:55 | 12:22 |
| Pull request closed unmerged | 11:33:07 | 12:34 |

The local fixed check took about 3 minutes of this. CI repeats it, so an urgent rollback could skip
it and save that time.

## Checks

- Local: fixed check exit 0, 1,778 passed and 21 skipped (the skips were not examined). Site
  install, type check and static build exit 0.
- CI on 4a26c1f: `checks` and `site` passed on both the push run and the pull request run. `site`
  includes the browser check of the built site.

## Preview

Address: https://rollback-rehearsal-1222.transparencyincare.pages.dev
(this deployment: https://b282af14.transparencyincare.pages.dev)

- `/`, `/method` and `/corrections` answer 200.
- Compared with `git show 4bb4a13:site/public/data/<file>`: `meta.json`, `actions.json`,
  `services.json`, `providers.json` and `states.json` are each byte-identical.
- `meta.json` lists seven registers and no ACT, 2,432 actions on mapped services and 17,900 mapped
  services. The method page says again that the ACT is not collected.
- Production `meta.json` was byte-identical to `main` before, during and after (last read 11:33:08).
  It still lists the ACT: eight registers, 2,458 actions, 17,901 mapped services.

## Not rehearsed

- The merge itself, the production rebuild after it, and the check of the live site.
- Option 2, the Cloudflare dashboard rollback. It changes production and is the owner's.
- A rollback after a scheduled job has committed new data on top. `docs/decisions.md` expects
  conflicts in the data files and a rebuild by hand, which would take longer.
- Disabling a scheduled workflow first.
- A desktop and phone visual audit of the preview.
