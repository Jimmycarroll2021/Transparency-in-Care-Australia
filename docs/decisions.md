# Decisions

Newest first. One entry per decision: what, why, and what it rests on.

## 2027-01-01: Why the regulator acted, exact coverage and search (owner approved)

The owner's product audit of 2027-01-01 asked for the reason for each action to be shown, and the
owner approved a plan of four releases the same day.
- **Order.** (1) New South Wales notices printed over several rows are counted once. (2) Each action
  shows the laws cited, what happened where the register says, and the outcome where it prints one.
  (3) Wording says how far each register's records run; number matches and name matches are counted
  apart. (4) Search, services with no map point, and a link for each service.
- **Publishing.** Releases 1, 3 and 4 are published when their gates pass. Release 2 puts new wording
  beside named services, so the owner sees it first and says go. The owner said "go on all" on
  2027-01-01, before seeing the screenshots: it is published once the checks and the independent
  review pass.
- **Names.** A withheld service name that plainly names an organisation may be shown, but only after
  the owner has seen the list. The same "go on all" covers the names that are plainly an
  organisation; a name that may be a person's stays withheld, and the owner gets that list.
- **Business names are kept.** The owner settled the rule on 2027-01-01: "if it's a business name you
  keep it". A service name on the National Registers is kept unless the check finds that it gives a
  person's full name, or the first name or surname of a person who holds the approval. A first name
  alone ("Jenny's ELC") is otherwise shown. A name of two or three words, none of which says what it
  is, may be a person's and stays withheld. What a provider's own name needs to be shown has not
  changed. Trading names, which the site does not show, go by the earlier rule unless a centre
  carries the same name. On the site the services with no name went from 2,189 to 86: 2,105 are newly
  shown, and 2 that were shown are withheld because they give the name of the person who holds the
  approval.
- **Limits of that check.** A full name is found from a list of common given names, so a centre named
  in honour of someone is withheld or shown depending on that list and on the words around the name.
  Some were shown before this change and still are. Whether all centres named in honour of someone
  should show is the owner's to decide.
- **The containment test.** It was written for the old rule: it needed at least 1,000 withheld service
  names, and read 24 business names as people's. The owner agreed on 2027-01-02 to change those two
  things. The 24 are listed by provider in the test after each was read by hand, and any other
  withheld trading name shown as a service's still fails it. It also checks now that no service shown
  gives the name of the person who holds its approval.
- **Quality areas.** The owner decided on 2027-01-01 that ACECQA's permission already covers them: it
  is for "a service's current NQS rating and rating date", and the seven area ratings are part of
  that rating. They are shown as printed, in the standard's own order, with nothing worked out from
  them. Earlier ratings and last visit dates are not shown. This adds to the table
  "What the site publishes about named organisations" below.
- **Wording under rights.** South Australia reserves all rights, so its entries show the laws cited
  and never its own text, and each says so. For Queensland, Tasmania and the Commonwealth the licence is
  confirmed first. Confirmed 2027-01-01: all three are CC BY 4.0
  (`research/2027-01-01-register-licences.md`), so their words are quoted with credit.
- **Labels.** `data/law-topics.csv` gives each law a plain-English label beside its own heading. The
  label is used only when the register prints that heading or a short form of it; registers sometimes
  print a number beside another law's heading, and then the printed heading is shown in quotation
  marks. A law that is only mentioned inside another law's heading is not listed.
- **Outcomes.** South Australia and Tasmania print whether the requirements were met. The site says
  it in its own words and names the notice the register names. Where the entry is not that kind of
  notice (12 South Australian entries), it says so and gives no explanation, because the register
  gives none. No other register held prints one.
- **Counts.** The headline and the state numbers count services matched by approval number in the
  window (1,316). Services matched by name alone (26) are given beside it and never added in.
  The state percentages are gone, because the registers cover different years. Each register's
  first and newest action date and the day it was last read come from the data. New South Wales
  files that have not changed are not saved again, so its importer records the day the last set read
  without a fault was saved (`data/nsw-register-read.txt`) and the site gives both dates. The day is
  the name of the imported folder, and importing an older folder again does not move it.
- **"None published".** The owner's wording was "No enforcement action found in the records we
  hold". The independent review found 24 services with that line whose name and suburb also stand on
  a register entry this site could not tie to them, so it reads "We found no enforcement action
  matched to this service in the records we hold". No match rule changed.
- **Search and links.** Every service on the National Registers is in search, the 353 with no map
  point included; each says it is not on the map, and the map's counts do not include them. The 92
  services that only an enforcement register names and that have no map point stay out. A service's
  link is `/?service=` and its approval number, not a page of its own: the host allows 20,000 files
  and there are 18,194 services. Matches are ordered by how well they fit what was typed, then by
  name, never by rating or actions. The privacy page says what the link sends to Cloudflare.
- **Misplaced lines.** Three New South Wales entries had a last line that hangs over the border below
  it. Two went to the next service and one was lost. Text now belongs to the row it starts in. No
  reason had been published, so no correction was needed. The record ids of five rows changed with
  their text; nothing public uses them. Laws with a letter suffix of more than one letter, such as
  Regulation 102AAC, are now read on the rows that print them.

## 2026-12-23: Commonwealth register imported from the owner's save (owner instruction)

Owner instruction of 2026-12-23: "import Commonwealth". Both register pages were saved from the
owner's browser that day and passed every check a fetched page gets: 97 entries on the current
page and 139 on the past page. The department prints "Last updated" 3 December 2026 on the first
and 2 December 2026 on the second. The previous copy was of 2026-10-29 (149 and 87).
- **What changed on the register.** 236 entries before and after. 52 moved from the current page
  to the past page (37 of them with the printed location changed), 176 stayed where they were, 8
  are gone and 7 are new. One entry that stayed is now printed twice and is counted once.
- **The eight that are gone** are all conditions on approval, and are on neither page. Four had
  ended by their printed end date; four had an end date still to come. The register gives no
  reason, so none is assumed. The site shows what the register shows now, as for every register, so
  the four of them it listed are no longer listed. Their absence is not a finding of any kind.
- **The new entries.** Four are listed on a service: each has one candidate provider, one service
  of that name under it, and the same suburb and state on the register and the National Registers.
  Two are withheld as possible individuals and match nothing. The seventh is held, below.
- **One entry held off the site (default, reversible).** Record `420f77e9c4930719` prints no type
  of sanction. Another entry has the same service, provider, dates and wording and does print
  one; only the suburb differs: the held entry prints the one the
  National Registers give for the service, the listed entry (`ae94ecf7c0ca2d42`) another. It is probably the same action entered twice, and listing both
  would show one service with two actions. It is in `data/withheld-records.csv`, so the site
  counts it as withheld and does not list it; the project's tables keep it. The record id
  depends on the page the entry is on, so the hold has to be renewed if the entry moves to the
  past page. To show it, delete that line and rebuild the site data.
- **ABNs.** All 43 printed ABNs were looked up again. None is new and every answer is
  the same as on 2026-12-22, so `data/abn-entity-checks.csv` did not change.
- **Reverse it** by reverting the merge commit of this change. That takes out the two saved pages
  as well, so the site and every later rebuild show the copy of 2026-10-29 again. If a scheduled
  job has committed on top, rebuild after the revert.

## 2026-12-22: "Last checked" on the ratings, the About and Privacy pages, and a rollback rehearsal (owner approved)

Owner instructions of 2026-12-22: "last checked yes", "about page yes", the rollback rehearsal and
the email figures.
- **Last checked.** The site and the method page now give two dates for the National Registers:
  when they were last checked, and when the copy shown was saved (a check that finds no new version saves no
  new copy). The date lives in `data/national-registers-checked.txt`. Only the daily job writes
  it, with the UTC date taken before the download, and only when the collector accepted both
  files; a failed or refused download never moves it. `scrapers/build_site_data.py` copies it to
  `captured.ratings_checked` in `meta.json` and never reads the clock, so a weekly or local
  rebuild carries the date forward and cannot move it. With no file the field is null and the
  site shows the saved date alone, as before. The first value, 2026-12-22, rests on the scheduled
  run of that day (01:21 UTC), whose log shows both files unchanged against the copies of
  2026-12-16.
- **The change to the daily job.** On a day with no new version the job used to commit nothing.
  It now puts the new date in `meta.json`, runs the same site gate as a rebuild (type check,
  build, browser check, all tests) and commits the two files, so `main` gets one small commit and
  the site one publish on every quiet day. Such a run takes about 7 minutes by the step times of
  an earlier run (an estimate; about 40 seconds before). If the gate fails nothing is published
  and the failure issue opens. The weekly job, the collector and the push script are unchanged.
  The rule that marks a state register as not refreshed still measures against the saved date,
  not the checked date; changing that is a separate call.
- **About and Privacy.** `/about` and `/privacy` are new, in the frame of the method page, linked
  from every page. Each statement rests on the README, the method and corrections pages, the
  corrections runbook or a check of the live site. Three things the owner asked to be stated are
  written as they are rather than as asked. (1) "No analytics" is not true of the live site:
  Cloudflare adds its Web Analytics script to every live page at the edge (seen in a browser on
  2026-12-22 on `/`, `/method` and `/corrections`: a script from `static.cloudflareinsights.com`
  and a report to `/cdn-cgi/rum`; no cookie and nothing in browser storage). It is not in the
  repo or the build, so only the Cloudflare dashboard can turn it off; the page says it is there.
  (2) "No personal data" is not true of email: writing to the corrections address gives the
  project the sender's address and message, and the page says so. (3) The corrections page says
  "We aim to answer within 48 hours", and both pages use those words. A browser test now fails if
  the built site asks any other host for anything.
- **What a correction email leaves in the repository.** The review of this change found that
  `scrapers/save_consent_evidence.py`, which the corrections runbook uses, would have committed
  the sender's address, the subject and the wording of a correction email, in a file named with
  the approval number. No correction had been saved. The script now has to be told the kind of
  record. For a correction the committed record carries the date, the sender's role and a
  checksum: no sender, subject, message id or wording, and not which record it is about (test
  first, `tests/test_consent_evidence.py`). The privacy page says that, and says that the fix
  itself is public and can show which record was wrong. A permission reply from a regulator is
  still recorded with its sender line and wording, as the ACECQA record of 2026-12-08 is;
  whether the sender line should stay is the owner's.
- **Rollback rehearsal.** Option 1 of the corrections runbook was rehearsed on a Cloudflare
  preview, up to and not including the merge, by reverting the ACT release
  (`research/2026-12-22-rollback-rehearsal.md`): 12 minutes 22 seconds from starting the revert
  to all checks green, the preview's five data files byte-identical to the commit before the
  release, production untouched. The revert conflicted in `BOARD.md` and this file, so the
  runbook now gives the command-line route beside the button. Option 2 (the Cloudflare dashboard
  rollback), the merge itself and a rollback after a scheduled job has committed on top were not
  rehearsed.
- **Email figures.** The eight outreach drafts in Gmail that print a figure or a register list
  now match the build (2,458 actions on 1,530 of 17,901 mapped services, eight registers, the
  Northern Territory the only gap); the three access requests print none. Changed in place, no
  recipient added, nothing sent. The journalist brief had one wrong sentence about the ACT
  entries not listed on a service, corrected here.
- **Still the owner's.** Whether to turn Cloudflare Web Analytics off (the privacy page then
  changes); whether the privacy page should also say that the saved register copies in the public
  repository can contain names as printed (the README says so; the page speaks of the site only);
  whether the committed record of a regulator's reply should carry its sender line; option 2 of
  the rollback; sending the emails; the history push.
- **Reverse it** by reverting the merge commit of this change: the two pages, their links and the
  check date go, and the daily job commits nothing on a quiet day again. After a daily run has
  committed a new date the revert conflicts in `meta.json`; take the reverted workflow and
  builder, delete `data/national-registers-checked.txt` and run
  `python3 scrapers/build_site_data.py`.

## 2026-12-22: The ACT register is published (owner approved)

Owner instruction of 2026-12-22 ("publish ACT"), which also settled the two points item 7(d) of
the owner list had left open: how a suspension's period is shown, and the credit wording.
- **What is published.** The first capture of the ACT regulator's Enforcement Actions register:
  the index and the 37 entry pages it lists, read on 2026-12-22 with 20 seconds between requests,
  as the site's robots.txt asks. The table parsed from it is committed, the weekly job reads the
  register again every week, and the offline rebuild parses it. The saved pages are committed as
  answered, with every name the regulator printed, as the other registers' saved pages are; the
  owner list said so before the word was given.
- **Matching.** No match rule changed. Every entry prints a service and a provider approval
  number, and all 37 rows join by number, none by name: 25 to a service on the National Registers
  (each in the ACT, each under the provider number its entry prints), 10 to a provider only,
  because the service number is not on the current registers, and 2 to a service the registers no
  longer list. For those 10 the provider's legal name on the registers is the name the entry
  prints (once with "(Administrators Appointed)" added on the registers). The shared name rules
  withhold 10 provider names and 13 service names; each such row still joins by its numbers.
- **On the site.** 26 ACT actions on 22 mapped services, 1 on a service that is not drawn, 2
  counted against providers with a service on the map and 8 against providers with none.
- **Suspensions.** Each of the four suspension entries states its period in its details as a
  length and a start ("suspended for three months commencing 3 September 2026") and prints no end
  date. The parser keeps the length and the start as printed (`suspension_length`, `start_date`),
  and only where the details print one such sentence whose date reads as a date. No end date is
  worked out: the register prints none, and does not say whether a period counts its first day.
  A suspension on a service record now shows the period its register prints, or says that no end
  date was read and that it may have ended. That applies to every register: six New South Wales
  suspensions now show the start and end dates that register prints, which were already in the
  table and not shown. All four ACT suspensions name services that are not on the current
  National Registers and providers with no service on the map, so none of them is on a service
  record today; they are in the committed table and in the method page's accounting.
- **Credit.** The ACT publishes under CC BY 4.0. The owner's wording, shown beside the ACT
  register on the method page, in the About panel's attribution list, in `llms.txt` and in the
  README: "ACT entries: © Australian Capital Territory, used under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). This site sorts each entry into its own categories and withholds some text."
- **Still the owner's, nothing done:** whether to tell CECA that its register is shown here
  (contact); the name rules that withhold some ACT organisations; whether to carry the rest of
  the "Details" text and the register's summary count table; whether a row should link to its
  own entry page where no name on it is withheld (every ACT row links to the register page).
- **Reverse it** by reverting the merge commit of the release. That restores the tables and the
  site data of before, takes the collector out of the weekly job and the rebuild, and also takes
  away the suspension periods now shown for New South Wales. The rehearsal of 2026-12-22 (`research/2026-12-22-rollback-rehearsal.md`) showed the
  revert already conflicts in `BOARD.md` and this file, because the board follow-up edited the
  same lines; no code, data or site file conflicted, and with those two files settled the tree
  equalled the commit before the release. Once either
  scheduled job has rebuilt the data (the daily job rebuilds when the National Registers
  change; the weekly job runs Mondays 20:41 UTC) the revert also
  conflicts in the data files and must be finished by hand: take the ACT table out and rebuild
  (the join publishes any `*-enforcement-actions.csv` it finds). The restored gate test of #63
  fails while the table or any ACT capture is in the tree, so the checks block a half-done
  revert; whether later captures leave the tree is the owner's call, since saved pages are
  otherwise never deleted. The saved pages stay in the repository's history. The reader's crawl-delay change of #63 is not undone.

## 2026-12-22: Owner decisions on the held items

Owner instruction of 2026-12-22, in session. The owner said "last checked yes" (show when the
ratings register was last checked, with the change to the daily job that it needs), "about page
yes" (`/about` and `/privacy`, wording drafted by the agent), "show 10 rows" (next entry) and
"publish ACT" (pull request 63 and the ACT release). He also asked for the local-only files to be
recovered and backed up, for the rollback rehearsal, for the figures in the email drafts to be
updated once the counts settle, and for the history push to come last, after every pull request
is merged. He answered the open question about the rewritten copy; the answer is kept with the
private note beside the push script. The order of work is on the board under "Now".

## 2026-12-22: Six Commonwealth joins kept on rebuilds that have no ABR cache, one held (owner approved)

Owner instruction of 2026-12-22 ("show 10 rows": a match-rule update for the ten Commonwealth
rows that lost their join on automated rebuilds).
- **What was wrong.** The ABN entity stage checks every ABR business name of an ABN before it
  accepts a match. Business names that may name a person are withheld from
  `data/processed/abn-details.csv`, so the full lists exist only in the local ABR cache, and the
  cache was on no machine. Ten rows (nine ABNs) therefore failed closed on every rebuild since
  2026-10-31.
- **What was checked.** The ABN Lookup key was recovered and the 43 ABNs printed on published
  Commonwealth rows were looked up again on 2026-12-22; 41 responses are byte-identical to those
  of 2026-10-30. All nine ABNs are organisations on the ABR (seven private companies, one public
  company, one other incorporated entity); none is an individual or sole trader. With the full
  lists, seven rows (seven ABNs) match exactly one provider on the National Registers by the ABR
  entity name, and no other provider shares any of their business names. Three rows (two ABNs)
  match no provider and stay unmatched, with that reason in place of "not restorable".
- **Six joined, one held.** Six of the seven rows print the same provider name as the ABR entity
  name and are joined; one of them is also tied to a service by name. The seventh (record
  `18a70ac1526784f7`) is held: the register prints one provider name, and the ABN it prints
  belongs on the ABR to an organisation with another name, which is the provider the check found.
  The site would say that the action names that provider, and the register does not print its
  name. The independent review raised this after the owner's approval, so the row stays unmatched,
  with the reason in its join note, until the owner says "join the seventh row". The hold is the
  `hold_reason` column of the record; it applies wherever the join runs, and no later name stage
  may join a held row.
- **One thing to know about the six.** One row is printed under Victoria and the provider it
  joins has its only current service in New South Wales. The ABN stage has never had a state
  test; the printed name and the ABN both agree with the provider.
- **The rule.** Where the cache exists, the join records the result of each full check in
  `data/abn-entity-checks.csv`: the ABN, the sha256 of the ABR response, the provider approval
  number (blank for none), the date and, for a held row, the reason. It holds no name of any
  kind. A rebuild with no cache
  (the scheduled jobs) uses a recorded result only when the lookup table still holds the same ABR
  response and the names it can read give exactly the recorded result. In every other case (a
  changed ABR record, another or a second provider under the readable names, no record) the row
  is left unmatched as before. A full check that finds more than one provider removes the record.
- **Limit.** A rebuild with no cache cannot see a provider that joins the National Registers
  later under a name equal to a withheld business name. The full check would then call the match
  ambiguous, and the recorded result stands until the next rebuild with the cache corrects it.
  For the six joins recorded today the match would still be to the provider whose legal name is
  the ABN holder's own.
- **Reverse it** by reverting the merge commit of this change. Deleting
  `data/abn-entity-checks.csv` is not a reversal: a rebuild with no cache would then fail the ten
  rows closed, but a rebuild on the machine that has the cache would write the file again with no
  hold and join all seven.

## 2026-12-22: "Two quick replies" retired from the owner list by default

The owner list asked for two replies. Both are taken as defaults under `AUTONOMY.md` ("pick the
conservative, reversible default"), and the item is removed from `NEEDS_JIMMY.md`.
- "defaults ok": no commercial features, no risk scores or rankings and no naming of individuals
  are already rules in `CLAUDE.md`; the accessibility target of WCAG 2.1 AA is already in
  `.claude/rules/public-content.md`. Nothing changes.
- "VIC quiet": a page Victoria removes is not raised in the weekly issue. Nothing that runs today
  changes.
The owner can reverse either by saying "VIC flag" or by naming the default to change.

## 2026-12-22: Unattended Karpathy loop and project permission settings

Owner instruction of 2026-12-22. This supersedes the "Left alone" line of the 2026-12-11 entry
"Operating mode and hard stops installed" and narrows the disposable-workspace line in `CLAUDE.md`.
- `.claude/settings.json` clears `permissions.ask` (so feature-branch pushes and installs do not
  stall an unattended session) and unsets project-level `defaultMode`. Claude Code v2.1.257+
  ignores `bypassPermissions` in project settings anyway; unsetting `defaultMode` lets the owner's
  user setting or `--dangerously-skip-permissions` apply on this machine while fresh clones without
  it start in the default permission mode.
- The mechanical guardrails remain unchanged: `.claude/hooks/protect_raw.py`,
  `.claude/hooks/hard-stops.sh`, `.claude/hooks/post_edit.py` and the GitHub `main` ruleset
  (`checks` and `site`). Force-push entries are also added to `permissions.deny`.
- `AUTONOMY.md` adapts Karpathy's `autoresearch` (`program.md`) loop to this repo: live baseline
  read, strict zero-harm -> truthfulness/coverage -> simplicity objective order, merged-tree CI
  checks redirected to `/tmp/tica-*.log`, immutable hooks and snapshots, site preview gate
  preserved, and five unblocked work veins.

## 2026-12-18: CLAUDE.md rewritten by the owner; detail moved to the agent runbook

The owner rewrote CLAUDE.md. The detail it no longer carries (review checklists, hook enforcement,
current phase and licence position, layout, commands) moved word for word to
`docs/ops/AGENT-RUNBOOK.md`. The "Code changes" section was kept. The rewrite said Jimmy owns
merges; asked which rule stands, the owner answered on 2026-12-18 that the agent owns merges, so
the two lines about merging follow the entry "The agent merges once checks pass" below.

## 2026-12-18: The agent merges once checks pass

Owner instruction of 2026-12-18. This replaces the "Merges" line of the 2026-12-12 entry "One
board; release definition and review checklists", which said the owner merges every PR to `main`.
From now the agent merges a PR itself once its checks have passed. Why: the operating mode says
the owner is out of the loop, and the old line contradicted it. The release gates in `CLAUDE.md`
are unchanged (CI green, independent review, a preview audit for a site or site-data change), and
so are the hard stops. `CLAUDE.md`, `docs/ops/CORRECTIONS-RUNBOOK.md` and the release-reviewer
agent now say the same. The same change adds a "Code changes" section to `CLAUDE.md`: change only
what the task needs, keep scripts simple, remove only what your own change left unused.

## 2026-12-18: WA imported from saved result pages

- First import from the owner's Drive folder: 64 result pages saved by the scheduled Gemini task
  on 2026-12-18, each reporting a total of 948. They hold 948 rows: every one of the 946 rows of
  the copy of 2026-12-10, and two newer actions (a compliance notice of 2026-10-30 and a
  condition imposed on 2026-11-12, each on a WA service by its printed approval number).
- `parse_wa_enforcement.py --import-dir DIR` assembles the saved pages as a read of the register
  and applies the checks a fetched read gets: the rows must equal the reported total. Two checks
  are added for imports, because a page left out or saved twice, or paging that repeats some rows
  and leaves out others, can still add up. Each page prints the records it shows, and the pages
  must run from record 1 to the total with no gap or overlap (the reviewer of #47 showed that
  one page saved over another passed without this). And when any row is printed more often than in the last good copy (a page printing another
  page's rows under its own numbers, found in the second review), or more than one in fifty rows
  of that copy is absent, the import is refused (`--accept-shrink` after checking the
  register). The capture date recorded is the day of the import, here also the day of the save.
- Effect on the site: WA capture date 2026-12-10 to 2026-12-18; 946 WA rows become 948; two WA
  services gain one action each, one of them its first. No row is removed and no existing record
  id changes. One service's two same-day actions swap order.
- The collector's own reader still honours the data host's robots.txt and reads nothing; the
  weekly job still lists WA as not refreshed by it. The method page says how WA is collected.
- WA's terms allow non-commercial use only; nothing here changes that use.

## 2026-12-18: NSW imported from saved files; the register is what its page links

- First import from the owner's Drive folder (saved by the scheduled Gemini task on 2026-12-18):
  the register page and the 20 PDFs it links. 18 PDFs are byte-for-byte the copies of 2026-10-29.
  Two differ: the 2024-25 third-quarter services file (165 rows against 166) and the 2025-26
  fourth-quarter services file (re-issued under a new name, the same 189 rows). The page no
  longer links the 2025-26 fourth-quarter involuntary suspensions file (one row).
- `parse_nsw_enforcement.py --import-dir DIR` reads a saved folder in place of fetching. Every
  check a fetched page gets still applies, each file is archived under the address the saved
  page gives for it, and the sidecar records that it was imported and from which folder. A
  folder missing a linked file archives nothing.
- New rule for which NSW documents are read: those linked by the newest register page held for
  which every linked quarterly PDF is held too. Why: the register moved address, so matching
  documents by address would have read the old and new copies of the same file twice; and a file
  the page no longer links is no longer published. A newer page with a link that is not held is
  passed over, so a partial save changes nothing. With no complete capture, every held document
  is read, as before.
- Effect on the site: 1,738 NSW rows become 1,736. The two that go are the action of 2025-01-31
  that NSW removed from its third-quarter file (withheld by hand since 2026-12-15, so
  `data/withheld-records.csv` is now empty) and one suspension of 2026-06-26 in the file NSW no
  longer links. No row is added and no other row's content changes. Every NSW source link now
  points at www.nsw.gov.au in place of the old education.nsw.gov.au address. Record ids of NSW
  rows change, because an id includes the document's address; nothing public uses them.
- The copies of 2026-10-29 stay in `data/raw/` untouched. 18 files are now held twice (about
  4 MB), once under each address.
- The collector's own reader still honours robots.txt and does not fetch NSW; the weekly job
  still lists NSW as not refreshed by it. The method page says how NSW is collected.
## 2026-12-18: Owner decisions: remove the address, and a scheduled Drive intake

- "rewrite history" (owner, 2026-12-18): the personal address is to come out of the public
  repository. A script builds the rewritten copy and pushes nothing; the owner runs it and the
  later push himself, because the agent's guard refuses history rewrites. The 192 saved request
  records get "[address removed 2026-12-18]" where the address was, so they stop being
  byte-for-byte what was written at fetch time; nothing else in a snapshot changes. GitHub keeps
  the old commits until its support purges them, which only the owner can ask for.
- Scheduled intake (owner, 2026-12-18): a monthly Gemini task is to save the Commonwealth, NSW
  and WA registers into a Drive folder, and the agent imports from there. The agent advised that
  the NSW file folder and the WA register host refuse automated readers in robots.txt and that a
  scheduled task is one; the owner decided to include both. The agent's own collectors still
  honour robots.txt and do not fetch those addresses.
- Consequences: nothing was imported when this was decided (NSW was imported later the same
  day, entry above). Each import is a pull request with row counts against
  the held copy. A WA copy is used only if its rows add up to the register's own total. Before
  the first NSW or WA import goes live, the method page and the known-gaps text must say how
  those two registers are now collected.
## 2026-12-17: Checks required on `main`

- #36 merged on the owner's word. The daily job was run by hand with a rebuild: it pushed with
  the deploy key, shown by the checks workflow starting on its commit (a push with the Actions
  token starts no workflow). Only then was the ruleset "main: checks and site required" created
  (id 29780399): the `checks` and `site` jobs are required, deploy keys bypass. The job was run
  again and pushed through the rule.
- Effect: nobody, the agent included, can merge to `main` on red checks. The scheduled jobs
  still run their own tests before they push.
- Reversible: delete the ruleset in the repository settings.
- The owner's "yes to email in the repo" (2026-12-17) was not acted on: it can be read as
  "remove it" or "it can stay", removal means rewriting all public history, and the address is
  also the author of 172 commits. Put to the owner as one choice in `NEEDS_JIMMY.md`.
## 2026-12-17: Tasmanian register read again

- The Tasmanian page answered 200 to the collector on 2026-12-17 (robots.txt read first, as
  always). The copy of 2026-10-29 held one action; this one holds four, so three actions the
  regulator has published since are added: two emergency action notices (2026-02-18 and
  2026-03-30) and one compliance notice (2025-05-19), each on a Tasmanian service by its printed
  approval number.
- Run by hand from the owner's machine with the ordinary collector. No rule or parser changed.
- The older entries on that page that name a provider and print no service number are still not
  in the table; the method page says so.
- `docs/media-brief.md` keeps its figures of 16 December and says they are of that date.
## 2026-12-17: A printed number is not enough on its own

- What: `join_enforcement.number_match_refusal`. A printed service number is refused when a
  state's register prints it for a service in another state, or when the postcode printed beside
  it differs from the service's and neither the service name nor the provider number printed
  agrees. A refused row is left unmatched: no service, no provider, no stub.
- Why: five actions were on the wrong services (2026-12-15). Withholding them by hand fixed the
  site; this fixes the cause, so the next one cannot be published.
- A postcode must be printed for the second case. The first draft refused on any two printed
  details that disagreed, and it caught a sixth record: a 2019 Western Australian action that
  prints no postcode, an earlier service name and an earlier provider for a service that still
  holds the number. That is a service that changed hands, not a wrong number, so the draft was
  tightened. A service keeps its number and its address when it changes hands.
- Measured on the registers of 2026-12-16: the rule changes exactly the five known records and
  no other row of 3,616. `actions.json` is byte for byte the same. The five lines leave
  `data/withheld-records.csv` in the same change; the five actions move from "withheld" to
  "could not be tied" in the method page's accounting (withheld 6 to 1, not tied 335 to 340).
- This changes what counts as a match. The owner approved it ("match rule ok") and merged it
  (#41) on 2026-12-17.

## 2026-12-15: Method and corrections pages; what the source audit changed

- The site had no method page and no corrections page. Both now exist at `/method` and
  `/corrections`, with figures read from the site data at build time so they cannot go stale.
- Every statement and all 2,579 actions were checked against their sources with extraction that does
  not use the project's parsers: `research/2026-12-15-public-claims-source-audit.md`.
- The number of services on the National Registers was wrong (18,327). It counted 109 approval
  numbers seen only on enforcement registers; the register had 18,218. `services_total` is gone from
  `meta.json`, replaced by two counts with one meaning each.
- All 3,579 published actions read are now accounted for, including the ones the site does not show.
- An action dated before a service's approval was last transferred now carries a note, because the
  panel names today's provider. The note says "may", since the register gives only the last transfer.
- StartingBlocks stays "the authoritative record": that is what the project told ACECQA it would say.
- Jim set the corrections target at 48 hours. The public log never names a service.

## 2026-12-15: Five actions taken off the wrong services

- Found by a source audit that re-read every action without the project's parsers: three Western
  Australian register rows (one prosecution, one cancellation, one compliance notice) were shown
  on three unrelated Queensland services, marked "matched by approval number".
- Two rows print a seven-digit service number, which the parser pads to eight. The third prints a
  full number that belongs to another service. In each case the National Registers list the number
  as a Queensland service under a different provider.
- A second sweep compared every number match with the name, provider and postcode printed beside it.
  It found two more inside one state: a South Australian compliance notice and a Western Australian
  tribunal proceeding, each printed with another service's number. Nothing printed agreed.
- All five are withheld through `data/withheld-records.csv`. A new test fails if an action from a
  state register is ever shown on a service in another state. Another
  fails if a number match is shown when nothing else printed agrees.
- The matching rule itself is not changed here: refusing a number match when the states differ
  changes what counts as a match, which needs Jim. Until then the list and the tests hold the line.

## 2026-12-15: One NSW action withheld: no longer in NSW's current register file

- Jim saved NSW's current 2024-25 Q3 "service enforcement action information" PDF from a browser
  on 2026-12-15 (www.nsw.gov.au; its robots rules bar automated reading of that folder). Parsed
  with the collector's own reader, it has 165 rows against the 166 in the copy held from
  2026-10-29. Every other row is identical; the one gone is a compliance notice dated
  2025-01-31 for service SE-00014723 (record e08dc774d98e333b).
- The old education.nsw.gov.au address still serves the 166-row file (same size, date and tag),
  but the current register page links the 165-row one, so the site follows the current file.
- Withheld through `data/withheld-records.csv` (the corrections runbook), not by editing raw data.
  The user's saved copy is not archived to `data/raw/`, which is written only by scripts. The
  line comes off when NSW's register is next read in full (NEEDS_JIMMY item 2), at which point
  the record drops out of the data itself.

## 2026-12-13: Scheduled jobs push with their own key; checks required on `main`

- The owner added a write deploy key (`scheduled-jobs`) and the `JOBS_DEPLOY_KEY` secret on
  2026-12-13. Both scheduled jobs now check out with that key, so their pushes to `main` are
  made by the key and not by the Actions token.
- Order: merge this; run the daily job by hand with "rebuild" (a rebuild always changes the
  build time, so it always pushes) and confirm the push was made with the key, because the
  checks workflow starts on that commit; only then switch on a ruleset on `main` requiring the
  `checks` and `site` jobs, with deploy keys as the bypass; then run the job once more to prove
  it pushes through the rule. The rule first would have stopped the daily ratings update.
- Each job stops at once if the key is not in use (checkout falls back to the Actions token when
  the secret is empty), so a missing key fails loudly instead of at the push.
- Side effect, wanted: a push made with a deploy key starts the checks workflow, which a push
  with the Actions token did not. Every scheduled commit to `main` is now checked after it lands.
- The scheduled jobs still run their own tests before they push; the site gate inside those jobs
  is a separate card.
- Reversible: delete the ruleset, the `ssh-key` line in the two workflows, the deploy key and
  the secret.

## 2026-12-13: A withheld name is withheld in every spelling

- Found by the containment test: one centre's name was withheld as a service name, while the same
  words with a dash standing between them stayed as its provider's trading name in
  `provider-profile.csv` and `enforcement-by-provider.csv`. Neither table feeds the site.
- Cause: the pipeline remembers a withheld name by a key, and the key treated the two spellings
  as different names. The key now ignores Unicode form, apostrophe style, dashes (joined or
  standing alone), spacing and case (`profile_providers.spelling_key`).
- Result on the 2026-12-12 data: that one trading name is now withheld in both tables. No other
  cell changed in any table, and the site data is unchanged. The containment test's one listed
  exception is deleted; it now allows none.
- Not done: teaching the person check itself to read through a lone dash. Tried on the same
  data, it withheld 212 more service names, about 210 of them on the site, and 180 of the 212
  were a chain's name followed by a place. That loses real information for no person protected,
  so the rule for what looks like a person is unchanged.

## 2026-12-12: Containment test

- `tests/test_containment.py` reads the names the pipeline withheld from the raw register
  snapshot the outputs were built from, and fails if one is a value in the site data or a cell in
  a derived table. It reports the file and a count, never the name. It runs in CI and before
  either scheduled job publishes.
- "Person name" here means: the legal name of a withheld provider that is classed as an
  individual or a trust or carries any other person signal (a title, an estate, a family trust, a
  company acting for a trust named after a person); a service name withheld by the name rule;
  and, for service names only, a withheld trading name. Provider names withheld only because
  there was no evidence of an organisation are left out: many are ordinary business names that
  are also published service names.
- One institution whose name carries a person signal is listed in the test with its reason.
- The two committed register copies are skipped (owner decision 2026-10-30).
- Limit: it matches whole values. A name inside a longer sentence is the prose rule's job; the
  site publishes no free text.
- Result on 2026-12-12: nothing in the site data. One defect in the committed tables: a
  centre's name is withheld as a service name by the join but kept as its provider's trading name
  in `provider-profile.csv` and `enforcement-by-provider.csv`, because the profile is written
  without the names the join knows. The same name is in the committed register copy, so nothing
  new is exposed, but the rule is not applied evenly. The test pins this one case and fails on
  any other, and on its fix, so the entry cannot outlive the defect. Fix carded on `BOARD.md`.

## 2026-12-12: Withholding one record; required checks not switched on

- A record under correction is taken off the site by listing its `record_id` in
  `data/withheld-records.csv` (date and reason required). The site data build leaves it out of
  every list and count. Why a list read at build time: it survives the daily and weekly rebuilds
  and never touches a saved register copy.
- The About panel states how many published actions are withheld. The service itself is not
  marked: in a matching error the action is not that service's, so a mark would repeat the error.
- Register capture dates still use every row, so a withheld record cannot make a register look
  older than it is.
- Owner asked for `main` to require the tests and the site gate. Not done: a required check also
  blocks the scheduled jobs' commits, and GitHub refuses to exempt its own Actions app on a
  personal repository. The jobs need a deploy key first (NEEDS_JIMMY.md item 6).

## 2026-12-12: One board; release definition and review checklists

- **What.** `BOARD.md` replaces `PROGRESS.md` as the only status file: the 5-line status block, a
  register freshness table, three tracks (trust and site, media launch, graph and gaps) and a log.
  `NEEDS_JIMMY.md` is rewritten to the current seven owner items. `CLAUDE.md` gains the release
  definition and the review checklists by path touched.
- **Why.** Status was spread over `PROGRESS.md`, a local board, a kanban page and GitHub issues.
  The owner asked for one place. The risk that matters is a wrong record against a named
  provider, so Track 1 (trust and site) gates any media pitch.
- **Merges.** The owner merges every PR to `main`.

## 2026-12-11: Collector round two merged (#26)

- **What.** QLD, VIC, SA, TAS and Commonwealth collectors now fail closed on fetch errors,
  snapshots with no capture time, and pages left with no usable copy.
- **Evidence.** Full suite 1441 passed; an offline rebuild gives data tables identical to main's;
  an independent reviewer rejected the first version (SA could report success on an incomplete
  read), the gap was fixed, and the second review approved.
- **Gates.** No site file or public sentence changed, so the browser, link and sentence checks had
  nothing to check. The live site is checked after the deploy.
- **Left open.** A page a listing no longer names gives exit 0 for VIC and exit 4 for SA. That is a
  product choice, listed in NEEDS_JIMMY.md.
- **Effect on the jobs.** TAS and the Commonwealth now exit 4 where they exited 2; the weekly
  health issue treats both as not refreshed, so its list does not change.

## 2026-12-11: Operating mode and hard stops installed

- **What.** CLAUDE.md gained the "Operating mode" section. `.claude/hooks/hard-stops.sh` is a
  PreToolUse hook on Bash that blocks five things only: a manual Pages deploy to the production
  branch, making a repository public, forced pushes and history rewrites, a direct push to `main`,
  and DNS or email-routing changes. PROGRESS.md and NEEDS_JIMMY.md were created.
- **Why a hook.** The owner runs in bypass mode, where permission rules do not apply. A hook still
  runs. No `ask` rules, allow-lists or mode settings were added.
- **Left alone.** The `ask` rules and `defaultMode` already in `.claude/settings.json` predate this
  and were not touched; listed in NEEDS_JIMMY.md.
- **Deploy command.** CLAUDE.md no longer documents a manual production deploy. Production deploys
  only by merging to `main`; previews use `--branch <preview-name>`.
- **Scheduled jobs.** The daily and weekly GitHub jobs still commit to `main`. They run in GitHub
  Actions, not through this hook, and each rebuild is gated by the test suite in the job.
- **Gates not yet automated.** Browser check, link check, containment test and the reviewer
  subagent are done by hand until built. The closest existing checks are the name-rule tests
  (`tests/test_person_names.py`, `tests/test_common.py`).

### Mission

Show, in one place and without judgement of our own, what Australian regulators have officially
published about each approved childcare service and provider (quality ratings and enforcement
actions), every item linked to the public register it came from.

### What the site publishes about named organisations, and the source of each

| Published item | Source | How it is cited on the site |
|---|---|---|
| Service name, address, suburb, service type, approval number (SE-), approved provider (PR-) | ACECQA National Registers, daily snapshot (used under ACECQA's written permission of 2026-12-08) | Capture date shown; StartingBlocks link per service where one is held |
| NQS overall rating and rating date | National Registers. Ratings are issued by state and territory regulatory authorities | Agreed attribution, capture date, StartingBlocks link |
| Enforcement actions: date, action type, regulator | NSW, VIC, QLD, SA, WA and TAS regulators' published registers, and the Commonwealth CCS enforcement register | Link to the register or file per action; capture date per register |
| Match quality | This site's join. Matched by approval number, or by name only | Name-only matches are always labelled as not confirmed |
| Provider totals: number of services, states, actions against the provider | National Registers and the registers above | As above |
| Provider groups by shared ABN | ABN Lookup (ABR) | ABN shown |
| Group links between providers | Modern Slavery Register statements | Link to the statement and its reporting period |

People: the site does not set out to name individuals. A provider's name that may be a person's, and a
service's name that the name rule finds to be one ("Business names are kept" above), is withheld, and
the free text of that row with it. The rule is a
heuristic (README, "How data is collected"), so the containment test in the gates matters.

Known accuracy gaps are in CLAUDE.md under "Known gaps": NSW, WA, TAS and the Commonwealth
register are frozen at older copies, shown on the site by their capture dates.
