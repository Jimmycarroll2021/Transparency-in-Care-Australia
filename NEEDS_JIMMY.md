# Needs Jimmy

One list, ordered by risk reduced. Nothing here blocks other work. Max 7 items.

1. **Approve one matching rule (1 min).** A printed approval number was accepted even when
   nothing else fitted. That put five actions on the wrong services. The rule is written and
   tested (pull request "A printed number is not enough on its own"): do not match by number if
   the service is in another state, or if the postcode printed differs and neither the name nor
   the provider printed agrees. It changes only those five records, which stay withheld
   meanwhile. Reply "match rule ok" and the merge word for that pull request.
2. **Refresh path for NSW, WA and TAS (10 min).** Their sites refuse automated reading. For each:
   (a) you email the regulator for permission or a feed, or (b) you save the files from a browser
   on a set cadence and I add a manual import. WA also has (c) remove WA until permission is
   held. Reply for example "NSW b, WA a, TAS b".
3. **Commonwealth register, monthly (5 min).** In a browser, save the current and past
   enforcement register pages from education.gov.au, then run
   `python3 scrapers/parse_cth_ccs_enforcement.py --current-file F --past-file G`. Held copy:
   2026-10-29.
4. **Back up the local-only files (10 min).** Git does not hold `data/evidence/private/` (the
   ACECQA letter), `.env` (ABN Lookup GUID) or `data/raw/abr-lookup/`. Copy them somewhere of
   your choosing. Also save the written legal advice:
   `python3 scrapers/save_consent_evidence.py --source legal-review --input FILE --sender-role "ROLE"`.
5. **Make the checks mandatory on `main` (5 min).** Tried 2026-12-12 and not done: GitHub will not
   let the scheduled jobs through a required check, so switching it on would stop the daily
   ratings update. The jobs need their own key first. In a terminal, in the repo folder:
   `ssh-keygen -t ed25519 -N "" -f /tmp/jobs-key`, then
   `gh repo deploy-key add /tmp/jobs-key.pub --allow-write --title scheduled-jobs`, then
   `gh secret set JOBS_DEPLOY_KEY < /tmp/jobs-key`, then `rm /tmp/jobs-key /tmp/jobs-key.pub`.
   Reply "key set": the agent then points both jobs at the key and switches the rule on, with
   the tests and the site gate required. Reversible: delete the rule and the key.
6. **Two quick replies (5 min).** "defaults ok" confirms: no commercial features, no risk scores
   or rankings, no naming of individuals, accessibility target WCAG 2.1 AA. "VIC flag" raises a
   page Victoria removes in the weekly issue as South Australia does; "VIC quiet" leaves it.
