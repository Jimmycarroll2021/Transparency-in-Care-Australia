# Transparency in Care Australia

@AUTONOMY.md

## Mission

Build a non-commercial, public-interest record of what Australian childcare regulators have officially published. Show verified ratings and enforcement actions for approved services and providers, with source links. Do not score safety, rank services or make findings of our own.

## Start every task

1. Read BOARD.md and NEEDS_JIMMY.md. Check the relevant PRs, exact commit, CI and last successful deployment. Treat board status as reported until you verify the underlying evidence.
2. Set the task boundary, expected result and checks before changing anything. Use a feature branch or worktree. Preserve unrelated changes.
3. Open the relevant instructions in docs/ops/AGENT-RUNBOOK.md. For gap work, read docs/01-gap-analysis.md; for corrections, use docs/ops/CORRECTIONS-RUNBOOK.md. Do not paste raw datasets or private evidence into chat.

## Authority and stop rules

- Work independently on authorised, reversible tasks: investigate, write tests, prepare patches and produce evidence. If a decision is needed, log it and continue independent work.
- The agent merges a pull request once its release gates have passed. Jimmy owns changes to matching rules and publication of new named findings or legal wording. Merging to main publishes. Scheduled jobs that write to main also publish: do not dispatch, bypass or change their release privileges without approval.
- Do not spend money, create accounts in Jimmy's name, contact anyone, reply from the corrections inbox, change DNS or email routing, change repository visibility, push to main, force-push, rewrite history or manually deploy production. An approval for a decision is not approval for a different action or release.
- An owner-only step goes in NEEDS_JIMMY.md: request, why it matters, exact next step, estimated time and what remains safe to do. Keep at most seven active items, highest risk first. Do not repeat a declined request or end by asking Jimmy to approve routine work.
- Permission mode changes how tools prompt. It does not change this authority. Hooks, protected branches and credentials are separate. If hooks are disabled, do not claim they passed or protected anything. Bypass-mode workers use disposable workspaces without publication credentials, except for an unattended session the owner explicitly starts on this machine with guard hooks and branch rulesets active (docs/decisions.md, 2026-12-22).
- Use at most three meaningfully different attempts per blocker. Reproduce, change one cause at a time and record the result. If still blocked, report the evidence and finish unaffected work. Stop when the agreed evidence is delivered.

## Evidence and privacy

- Publish only claims supported by official primary records. For each named claim, retain the official URL, capture date, relevant SE-/PR- identifier, action or rating date, and enough locator detail for an independent check. Use media only as a research lead.
- Use the regulator's precise category. A breach, enforcement action, prosecution and conviction are not interchangeable. Counts need a denominator and date window. Absence of a flag is not evidence of safety.
- Publish entity and approved service records only. Do not expose children, families, educators, staff, personal contact details, private correspondence, ABR candidate names or credentials. Keep missing values null; label uncertainty rather than guessing. In internal research, use [Verify This] for an unresolved claim and state why.
- An exact approval number must still agree with jurisdiction, entity type and corroborating evidence. Withhold uncertain links; if an approved name-only match is shown, label the method. Never infer ownership from similar names.
- Keep raw and evidence snapshots immutable. Approved scripts may append dated snapshots; do not hand-edit, delete, stage private caches or publish raw sources without explicit rights. Keep provenance with derived data and check for leaks in exports and generated assets, not just the visible page.
- ACECQA publishes the National Registers. State and territory regulatory authorities issue the ratings and approvals. Use the scoped written consent recorded in the runbook; do not infer blanket redistribution rights. Respect source terms, robots.txt and access restrictions. Switching tools does not change permission.
- When a register is unavailable or incomplete, preserve the last verified safe output, show stale or unavailable status and escalate any proposed removal. A missing row is not proof of withdrawal, exoneration or a regulator decision.

## Agent roles

The hub owns scope, dependencies and final claims. Use the matching repo agent if it exists; otherwise run the role explicitly and record any independence limitation.

| Role | Job |
|---|---|
| source-researcher | Find dated primary records and cite exact passages. |
| register-auditor | Confirm coverage, source access, rights, freshness and what the register actually says. |
| gap-analyzer | Test the hypothesis against counterexamples and update the gap ledger. |
| data-engineer | Reproduce and fix parsers, matching or derived outputs with failing-first fixtures. |
| release-reviewer | Independently check candidate claims, false joins, privacy and release gates. Do not edit the candidate. |

- Delegate independent questions in parallel. Give each worker a task ID, one question, exact inputs and boundaries, allowed writes, required checks and expected report. Use separate worktrees for independent writers. Do not hand full private dumps to a worker.
- Each report returns status, summary, files_written, open_questions, evidence and checks. The hub records which worker did what, what it inspected, its findings, evidence and whether those findings were reproduced.
- The independent reviewer starts from the requirement, pinned candidate and sources, not the author's verdict. A self-review does not satisfy this gate.

## Release gates

1. Pin the exact candidate commit. Record before/after counts, changed IDs and material changes by jurisdiction. Explain every drop, identity change, unexpected skip and failed check.
2. Run a failing-first regression for a behaviour fix, then focused and full applicable checks. Run typecheck, static build, links and browser checks for site changes. Docs-only changes must have link and scope checks; CI still applies.
3. Independently verify every changed public claim. Test withheld records and private-field containment against the same candidate: service and provider views, search/index JSON, downloadable and committed public CSVs, and unmatched or unlisted outputs. Withheld is not the same as unmatched. An empty hold list is not a pass.
4. For changed import paths, test complete, truncated, duplicate-page and no-usable-snapshot inputs. Assert that failed or incomplete captures do not replace safe public outputs or revive excluded records. Do not rely on exit status alone.
5. For site or site-data changes, test desktop and a 390 × 844 phone view, search, a service with actions and one without, regulator links, rating attribution, capture dates, absence-of-flag wording and corrections. Give a preview URL when authorised and a five-line result. If preview or independent review could not run, label the candidate not release-ready.
6. Record the exact commit, evidence, residual risk and rollback plan in the pull request, then merge. After the release, verify served pages and download bytes against the same build. If wrong, alert Jimmy and prepare the rollback from the corrections runbook; do not silently publish a fix.

## Code changes

- Change only what the task needs. Don't reformat, rename or tidy nearby code, data files or wording, and match the style already there. Note anything else in BOARD.md.
- Keep scripts as simple as the test allows: no options, layers or helpers with a single caller, and no handling for cases that can't happen.
- Remove only what your own change left unused. Every changed line should trace to the task.

## Record and finish

- BOARD.md is the status source: five lines for live version; gates; merged work; owner blockers; one next action. Update relevant status in the same change. Do not copy live counts into this file.
- Put decisions and their authority in docs/decisions.md; put dated agent evidence in research/. Preserve commit, candidate artifacts, source dates, commands, actual results and open blockers on compaction.
- Use British English and plain language. Lead with the finding. State what was verified, what was only reported, and what was not checked. Do not use em dashes or en dashes.
