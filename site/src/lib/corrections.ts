/**
 * Corrections made to what the site published, newest first. Never names a service, a provider or
 * a person: repeating a withdrawn record here would publish it again.
 */
export const CORRECTIONS_SINCE = "2026-12-15";
export const CORRECTIONS_LOG: { date: string; what: string; why: string }[] = [
  {
    date: "2027-01-01",
    what: "Nine New South Wales compliance notices, to eight services, were counted as 22. One service showed eight notices where the register has two. Each is now counted once.",
    why: "New South Wales prints a long notice over several rows of its register, with the approval number and date repeated on each. This site had read every row as a separate notice.",
  },
  {
    date: "2026-12-15",
    what: "Five actions were shown on services they had nothing to do with: four from Western Australia, one of them a prosecution, and one from South Australia. They were taken off the site.",
    why: "For two, this site had misread an approval number the register printed one digit short. For three, the register printed another service's number. Every number match to a service on the current National Registers was then checked again for the same fault.",
  },
  {
    date: "2026-12-15",
    what: "One Tasmanian action was shown with no date and left out of the count. It now has its date and is counted.",
    why: "The register gives the date in a form this site had not read.",
  },
  {
    date: "2026-12-15",
    what: "Actions dated before a service changed hands now say that they may have been issued to an earlier provider.",
    why: "They had been listed above the current provider with no note.",
  },
  {
    date: "2026-12-15",
    what: "The number of services on the National Registers was overstated, by 109 on the latest data. It now counts only services on the current register.",
    why: "The total had included approval numbers that appear on an enforcement register but not on the current National Registers.",
  },
  {
    date: "2026-12-15",
    what: "One New South Wales compliance notice was taken off the site.",
    why: "It was in the copy saved in October 2026 but is not in the file New South Wales publishes now.",
  },
];
