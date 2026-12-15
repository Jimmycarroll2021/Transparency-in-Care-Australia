"""Ask each register host's robots.txt (through the project's own check) whether the pages may be read."""
import sys; sys.path.insert(0, '/mnt/ai/Transparency-in-Care-Australia')
from scrapers import common
urls = {
 'ACECQA services export': 'https://www.acecqa.gov.au/sites/default/files/national-registers/services/Education-services-au-export.csv',
 'ACECQA national registers page': 'https://www.acecqa.gov.au/resources/national-registers',
 'NSW register page (new)': 'https://www.nsw.gov.au/education-and-training/nsw-early-learning-commission',
 'NSW old PDF address': 'https://education.nsw.gov.au/content/dam/main-education/early-childhood-education/regulation-and-compliance/register-of-published-enforcement-actions/Q3_Service_Enforcement_Action_Information_2024_2025.pdf',
 'VIC VECRA': 'https://www.vecra.vic.gov.au/enforcement-actions-september-2026',
 'QLD': 'https://earlychildhood.qld.gov.au/regulation/regulatory-approach/enforcement-actions',
 'SA ESB current': 'https://www.esb.sa.gov.au/early-childhood/compliance-and-enforcement/current-compliance-action',
 'SA ESB copyright': 'https://www.esb.sa.gov.au/copyright-disclaimer',
 'WA wa.gov.au page': 'https://www.wa.gov.au/government/document-collections/education-and-care-regulatory-unit-enforcement-actions',
 'TAS': 'https://educationandcare.tas.gov.au/families-and-communities/published-enforcement-actions-under-the-national-law/',
 'CTH': 'https://www.education.gov.au/early-childhood/providers/compliance-and-enforcement/enforcement-action-register',
 'ACT': 'https://www.act.gov.au/education-and-training/education-service-providers/regulating-early-childhood-education-and-care/enforcement-actions-register',
 'NT': 'https://education.nt.gov.au/committees-regulators-and-advisory-groups/quality-education-and-care-nt/enforcement-action-taken-by-regulatory-authority',
 'StartingBlocks': 'https://www.startingblocks.gov.au/find-child-care',
 'Legislation NSW (National Law)': 'https://legislation.nsw.gov.au/view/html/inforce/current/act-2010-104a',
 'Legislation VIC': 'https://www.legislation.vic.gov.au/in-force/acts/education-and-care-services-national-law-act-2010',
 'ABS': 'https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026',
 'MSR': 'https://modernslaveryregister.gov.au/statements/18433/',
}
for k, u in urls.items():
    try: print(common.robots_allows(u), '|', k, '|', u)
    except Exception as e: print('ERR', type(e).__name__, k)
