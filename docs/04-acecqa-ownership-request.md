# ACECQA follow-up: provider ownership links and NQF Snapshot files

**Status:** Draft, not sent. Saved as a Gmail draft in reply to ACECQA's message of 8 December 2026
(thread 1a2534d379925611). Send only after PR #13 (README wording fix) is merged to `main`, because
the email says the fix is done.
**To:** copyright@acecqa.gov.au (reply in the existing thread)
**Why:** ACECQA's permission of 8 December 2026 covers uses 1 to 3 of our request and the agreed
purpose only; "any change to the proposed use requires a renewed request". Phase 4 links providers
to company records and groups them, and the NQF Snapshot files are not National Registers data.
Both need a written yes before anything built on them is published.

---

**Subject:** RE: CM: Request for written consent under ACECQA Terms of Use: non-commercial reuse of
National Registers data for a public-interest transparency project

Dear Amanda,

Thank you for ACECQA's permission and for the guidance on the NQF Snapshot files.

We have corrected the wording you highlighted. The project README no longer refers to ACECQA
ratings or ACECQA services and providers, and it now states that quality ratings and service and
provider approvals are issued by the state and territory regulatory authorities, with ACECQA
publishing them in the National Registers. We will use that wording everywhere.

Because the permission is for the agreed purpose only, I would like to confirm two further uses
before we build anything public on them.

1. Linking approved providers to public company records

Since ABNs and ACNs are not available from ACECQA, we would:

- look up each approved provider's legal name from the National Registers in the Australian
  Business Register's ABN Lookup service, accepting an ABN only where exactly one current,
  non-individual record carries the same name;
- record the ABN, ACN, entity type and registration status from the Australian Business Register;
- identify corporate groups only from the Modern Slavery Statements Register, by exact ABN match,
  where a provider is listed in a group's statement as an owned or controlled entity; and
- show, on a provider's page, its group and the approved services held by providers in that group,
  each service with its current NQS rating, rating date and public enforcement history exactly as
  under use 3, plus counts with a stated denominator and date (for example, the number of the
  group's services that are rated Working Towards NQS).

Safeguards: no link is ever made from a shared name or brand alone; sole traders and any record
that may be an individual are excluded; each link shows its source and capture date; every page
states that the Modern Slavery register covers only large entities, so the absence of a group link
does not mean a provider is independent; and providers can seek a correction.

2. NQF Snapshot data files

We would like to use the NQS data and NQS time series data spreadsheets on the same terms as the
National Registers: dated copies kept for research, provider management type and final report sent
date shown alongside a service's current rating with the same attribution, and the historical NQS
data used to show how a service's rating has changed over time.

If either use, or any part of one, is not acceptable, please tell me which and we will leave it
out. All the conditions in your email, including the requirement that information is not presented
in a misleading or incomplete way, will continue to apply.

Kind regards,

Jimmy Carroll
Transparency in Care Australia
https://github.com/Jimmycarroll2021/Transparency-in-Care-Australia

---

## After sending

- Record the send date at the top of this file.
- Save the reply with `python3 scrapers/save_consent_evidence.py --source acecqa --input FILE
  --sender-role "ROLE"` and update the licence position in `CLAUDE.md`.
- Until a reply: no public display of provider groups, group-level counts or NQF Snapshot fields.
