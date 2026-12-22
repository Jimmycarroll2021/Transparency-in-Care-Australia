/** Site settings that change between preview and launch. */

/** Contact for corrections and right of reply. null shows a placeholder. */
export const CORRECTIONS_EMAIL: string | null = "hello@transparencyincare.org";

export const STARTINGBLOCKS = "https://www.startingblocks.gov.au/find-child-care";

/** What a shared link shows: each page under its own title and address, with the one picture (drawn from `app/share-card.svg`). */
export function shareCard(title: string, description: string, path: string) {
  const images = [
    {
      url: "/img/share-card.png",
      width: 1200,
      height: 630,
      alt: "Transparency in Care Australia. Approved children's education and care services in Australia on one map, with the enforcement actions found in regulators' published registers. Independent, non-commercial, public records. Absence of a published action is not evidence of safety.",
    },
  ];
  return {
    openGraph: { type: "website" as const, url: path, siteName: "Transparency in Care Australia", title, description, locale: "en_AU", images },
    twitter: { card: "summary_large_image" as const, title, description, images },
  };
}
