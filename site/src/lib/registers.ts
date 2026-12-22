/** The enforcement registers the site collects: where each one is, and how its copy is made. */
export const REGISTERS: { code: string; name: string; url: string; how: string; credit?: string }[] = [
  {
    code: "ACT",
    name: "Australian Capital Territory",
    url: "https://www.act.gov.au/education-and-training/education-service-providers/regulating-early-childhood-education-and-care/enforcement-actions-register",
    how: "Read every week: the register page and the page it links for each action. The regulator says it updates the register quarterly, publishes an action after its legal review periods are complete, or earlier where lawful to support a media release, and shows it for two years. It does not list infringement notices, compliance directions or prohibition notices one by one.",
    credit: "ACT entries: © Australian Capital Territory, used under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). This site sorts each entry into its own categories and withholds some text.",
  },
  {
    code: "CTH",
    name: "Australian Government, Child Care Subsidy enforcement action register",
    url: "https://www.education.gov.au/early-childhood/providers/compliance-and-enforcement/enforcement-action-register",
    how: "Saved by hand from a browser, because the website refuses this project's reader. It prints no service approval number, so every match is by name.",
  },
  {
    code: "NSW",
    name: "New South Wales",
    url: "https://www.nsw.gov.au/departments-and-agencies/early-learning-commission/how-we-monitor-sector/compliance-oversight/enforcement-actions-register",
    how: "Published as quarterly PDF files. This project's own reader does not fetch them, because the website asks automated readers to stay out of the folder that holds them. The files are saved from the website by a separate scheduled task, then checked and imported. A file the register page no longer links is no longer read.",
  },
  {
    code: "QLD",
    name: "Queensland",
    url: "https://earlychildhood.qld.gov.au/regulation/compliance-and-enforcement/register-published-enforcement-actions",
    how: "Read every week. It prints no approval number, so every match is by name.",
  },
  {
    code: "SA",
    name: "South Australia",
    url: "https://www.esb.sa.gov.au/early-childhood/compliance-and-enforcement/current-compliance-action",
    how: "Read every week: the current page and the pages for earlier years.",
  },
  {
    code: "TAS",
    name: "Tasmania",
    url: "https://educationandcare.tas.gov.au/families-and-communities/published-enforcement-actions-under-the-national-law/",
    how: "The website has at times refused this project's reader, so this copy can fall behind.",
  },
  {
    code: "VIC",
    name: "Victoria",
    url: "https://www.vecra.vic.gov.au/enforcement-action",
    how: "Read every week, from January 2026 onward. Victoria's archive of earlier actions is not collected.",
  },
  {
    code: "WA",
    name: "Western Australia",
    url: "https://www.wa.gov.au/government/document-collections/education-and-care-regulatory-unit-enforcement-actions",
    how: "The register is a search form on an outside host that asks automated readers to stay out, so this project's own reader does not read it. The result pages are saved from the website by a separate scheduled task, then checked and imported. A save is used only when its pages run from the first record to the last without a gap, its rows add up to the total the register reports, no row is printed more often than in the last copy, and no more than one in fifty rows of the last copy is missing.",
  },
];
