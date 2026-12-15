/**
 * Corrections made to what the site published, newest first. Never names a service, a provider or
 * a person: repeating a withdrawn record here would publish it again.
 */
export const CORRECTIONS_SINCE = "2026-12-15";
export const CORRECTIONS_LOG: { date: string; what: string; why: string }[] = [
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
