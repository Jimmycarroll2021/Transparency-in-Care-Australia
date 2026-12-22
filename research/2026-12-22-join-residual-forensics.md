# Join residuals traced to the saved registers

**Date:** 2026-12-22. **Question:** why do the rows the join report marks `other` and
`ambiguous_name` not join, and did any parser miss an approval number a register printed?

**Scope:** `data/processed/enforcement-join-report.json` as built on 2026-12-18 (`main` at
bc4ebc1): 3,619 rows, 340 unmatched, of which 6 `other` and 1 `ambiguous_name`. Each row was traced
to the saved register copy it came from in `data/raw/` and to the National Registers copy of
2026-12-16. Service and provider names are left out; approval numbers and record ids are used.
While this was being written the weekly job refreshed Queensland and Victoria (`main` at 910a37e,
2026-12-22: 3,620 rows, 341 unmatched, one new Queensland row with no name match). The seven rows
are the same on that build, and the before-and-after table below is against it.

**Method:** the seven rows were read in the saved copies with extraction written for this check
(poppler `pdftotext` for the NSW PDFs, plain text for the HTML pages), not with the project's
parsers. Then every `SE-` or `PR-` number printed anywhere in the snapshots the parsers used was
compared with the numbers in the parsed tables, register by register. For South Australia and
Western Australia the numbers printed in each entry were also compared with the numbers on that
entry's own row. That is a sweep of every row, not a sample.

## Finding (high confidence)

1. All seven rows are unmatched for a reason in the register itself, not in a parser. Six print a
   wrong or misprinted approval number. One (Queensland) prints nothing that tells two services of
   the same name apart. None can join under the current rules, and none was changed.
2. The sweep found six faults in what the parsers read. Four are in the South Australian parser
   and two in the Western Australian one. All six are fixed in the same change as this note, each
   with a test that failed first. No matching rule was changed. One further South Australian
   case, a heading that names two services, is a counting question and is left for the owner.
3. Tasmania's page prints eight actions and the parser reads four. The other four are archived
   entries in an older layout. That is a stated limit of the parser, not a slip, and is left for the
   owner (below).

## The seven rows

| Record | Register | What the register prints | What the National Registers hold | Why it does not join |
|---|---|---|---|---|
| `5f734334d1ec2826` | NSW, Q1 2025-26 services file | SE-4006774 (seven digits), a compliance notice dated 20/03/2025 | SE-40006774 has the printed name, street and postcode 2100 | The number is one digit short. The NSW parser leaves a malformed number empty and does not guess the digit. NSW rows without a usable number are not matched by name. |
| `a06f6d327206a50f` | SA, 2022-23 page | SE-00010889 with PR-00002539, postcode 5162, a compliance notice of 6 May 2026 | SE-00010889 is another service (postcode 5023, another provider). The printed name, address and provider belong to SE-00010212, which the same page prints correctly in two other entries | Wrong number printed. Refused by the owner rule of 2026-12-15: name, provider and postcode all disagree. |
| `5aaa8fef99d8a3f0` | WA | SE-00012513 with PR-4003151 (seven digits), postcode 6028, tribunal proceedings of 09/01/2024 | SE-00012513 is another WA service (postcode 6050, another provider). The printed name and address belong to SE-40019224; the provider is PR-40003151 | Both numbers misprinted. Refused by the same rule. |
| `8a457829570ca726` | WA | SE-0001202 (seven digits) with PR-00007050, postcode 6104, a cancellation of 21/02/2025 | Padded to eight digits it is SE-00001202, a Queensland service. Other rows for the same service print SE-00012402, which is not on the current registers | A digit is missing from the middle, not the front. Refused: the service is in another state. |
| `b979f24a19da2306` | WA | SE-00017630 with PR-40005790, postcode 6034, a compliance notice of 28/07/2026 | SE-00017630 is a Queensland service. The printed name and suburb belong to SE-00017639 | Last digit wrong. Refused: the service is in another state. |
| `2a06ea77b74388d1` | WA | An individual (withheld), a prosecution of 2016; the service cell prints SE-0001417 (seven digits) | Padded it is SE-00001417, a Queensland service. No current WA service has the printed service name | Refused: the service is in another state. |
| `f1d9f9448b019466` | QLD | No approval number and no address (the Queensland register prints neither); a prosecution of 15/04/2026 | Two Queensland services have exactly the printed service name, under one provider (PR-00000702): SE-00001053 in postcode 4123 and SE-00000942 in postcode 4510 | Nothing printed in the register row tells the two apart. The join never guesses between candidates. |

Notes on the table:

- The owner rule of 2026-12-15 leaves a refused row on no service and no provider
  (`number_match_refusal` in `scrapers/join_enforcement.py`). Five of the six `other` rows are that
  rule working as written. The sixth is the NSW number left empty.
- The Queensland row also fails to join its provider. The provider tables class PR-00000702 as
  `church_or_religious` and withhold its name, and a withheld name is never matched. That provider
  has 134 services. Whether the name rule should withhold it is the owner's call (the name rule is
  not changed without the owner).
- The Queensland row links a regulator PDF about the prosecution. It was not read for this note.
  `[Verify This]` It may name the suburb; if it does, the row could be settled by hand.
- A second WA row for the service in the third line (`76e8422d3b86ce4a`) prints SE-40091224, the
  real number with two digits swapped. It joins its provider by PR-40003151 and is not on the
  service. It is counted as joined, so it is not among the seven.

## Sweep: numbers printed against numbers read

Counts are distinct numbers in the snapshots each parser used for the 2026-12-18 build.

| Register | Rows | Numbers printed | Not read |
|---|---|---|---|
| Commonwealth | 236 | 0 | 0 |
| NSW | 1,736 | 1,191 | 0 |
| Queensland | 73 | 0 | 0 |
| South Australia | 455 | 347 | 4 |
| Tasmania | 4 | 10 | 4 |
| Victoria | 167 | 243 | 0 |
| Western Australia | 948 | 711 | 7 |

The Commonwealth and Queensland registers print no approval numbers at all. So none of their rows
marked `no_key_no_name_match` (99 and 20) has a number the parser missed. The 48 South Australian
and 5 Western Australian rows with that mark print no number either: every number the two
registers print is accounted for below.

### South Australia (four numbers not read, and two on the wrong row; four faults, fixed)

- **An entry read as part of the entry above it.** On the 2022-23 page the heading of the entry for
  SE-00010164 is typed onto the end of the last line of the entry for SE-40024424, so the page has
  no heading for it. The parser read the whole second entry (address, provider PR-00006069,
  contraventions, a compliance notice of 2 June 2026, outcome) as the outcome of the first. The
  action was missing from every table, and the note on the first entry carried the second entry's
  address and provider. Fixed: a section that prints the address or provider label twice is read
  as two entries, but only when the first has an action, a service number is printed before the
  second, and the second has a provider and an action of its own (a row with no provider of its
  own would escape the rule that withholds a person's name and street). The second takes its number only; its name runs on from other text and is not
  taken. It joins SE-00010164 by number, and the provider and postcode printed agree.
- **Provider label printed without a colon.** The entry for SE-00010405 prints "Approved Provider"
  with no colon before the name and PR-40015618. The parser read that line as part of the address,
  so the row had no provider and its address ended with the provider's name. Fixed.
- **Service number printed after the address.** One entry has no number in its heading and prints
  SE-40026404 at the end of its address line. The row had the provider's number only and was
  listed against the provider. Fixed: it now joins the service. The National Registers hold that
  number under the printed service name, provider and postcode.
- **Provider number printed after the address.** One entry for SE-00010181 prints PR-40036635 at
  the end of its address line and none beside the provider. The row had no provider number and no
  postcode. Fixed. The row already joined its service; the join now notes that the printed
  provider number differs from the one the National Registers hold for that service.
- **Not a fault:** SE-0021094 is printed a digit short inside the action text of an entry whose
  heading prints SE-40021094 in full.
- **Not changed:** one heading on the current page names two services, SE-00010227 and
  SE-00010902, for one compliance notice of 30 October 2026. The row is the first service's, and
  the second service does not show the notice. Listing it on both would count one notice twice in
  the totals, so how to count it is the owner's call.

### Western Australia (seven numbers; two faults, fixed)

- **The columns for the printed number held the normalised one.** `service_approval_number_raw` and
  `provider_approval_number_raw` are meant to hold what the register printed. The WA parser wrote
  the normalised number into them, so a number printed with seven digits looked as if the register
  had printed the padded eight. Fixed: 107 service and 146 provider cells now hold the printed text
  (most differ only by a space or a colon), and a row whose number is not printed with eight digits
  says so in its notes.
- **A number printed with a long dash was not read** (PR-00007653, one row). Fixed. The row already
  joined its service; the join now notes that the printed provider number differs from the one the
  National Registers hold for that service.
- **Five numbers are printed with nine digits** (PR-400002206 on two rows, PR-400022092,
  PR-400033151, SE-400010751, SE-400014150). They are misprints with an extra digit that cannot be
  located, so the normalised number stays empty. All six rows join by the other number printed on
  the row. The printed text is now kept.
- **Not a fault:** SE-40013266 is printed in a provider cell in place of the provider's number. The
  parser removes it from the name and does not use it, and says so in the row's notes.

### Tasmania (four numbers; a stated limit, not changed)

The page of 2026-12-17 prints eight actions. Four are current entries, which the parser reads. Four
are archived entries dated 2023, 2021 and 2015 in an older layout that prints a provider number
(PR-00005891, PR-00005896, PR-00005946, PR-40002961) and no service number. The parser does not
read that layout, and `tests/test_snapshot_safety_tas.py` says so. Reading them would publish four
more named actions and would need a name match to reach a service, so it is left for the owner.

## Before and after

| | Before (`main` at 910a37e) | After |
|---|---|---|
| Rows in the join | 3,620 | 3,621 |
| Joined | 3,279 | 3,280 |
| Unmatched | 341 | 341 |
| `other` | 6 | 6 |
| `ambiguous_name` | 1 | 1 |
| South Australia rows | 455 | 456 |
| South Australia joined to a service by number | 234 | 236 |
| South Australia joined to a provider only | 103 | 102 |
| Actions on mapped services (site) | 2,429 | 2,431 |
| Mapped services with an action (site) | 1,507 | 1,509 |

Every other register's rows and joins are unchanged. On the site, two South Australian services
each gain one compliance notice: SE-00010164 (2 June 2026) and SE-40026404 (11 December 2025). No
record id changed. Apart from these, the rebuild on this machine gave the same tables as the
weekly job's build, byte for byte. One label in `site/public/data/meta.json` differs:
`startingblocks_links_from` reads "carried forward" where the weekly job's build read "sitemap",
because this rebuild did not fetch the StartingBlocks sitemap again and used the 14,307 links the
weekly job had just saved. The site does not show that label.

## Not checked

- The regulator PDF linked from the Queensland row.
- Whether a regulator has corrected any of these misprints since the copies were saved (South
  Australia 2026-12-15, Western Australia and NSW 2026-12-18).
- Why each of the 172 rows marked `no_key_no_name_match` has no name match. Only missed numbers
  were looked for.
- The 151 rows withheld as likely individuals were not read one by one. The sweep covers their
  numbers.
- Intake: the Drive folder and its local copy hold nothing newer than the NSW and WA saves of
  2026-12-18, and no Commonwealth, ACT, NT, consent or legal file.

## For the owner (nothing done)

1. Five rows print a number that is wrong while the name, address and provider all point to one
   service (NSW 1, SA 1, WA 3), and one more WA row joins its provider and not its service for the
   same reason. A short reviewed list of printed number to correct number would place them. That is
   a matching rule.
2. The name rule withholds PR-00000702, a provider with 134 services that the tables class as a
   church or religious body.
3. Tasmania's four archived entries.
4. The South Australian notice issued to two services under one heading: one row or two.
