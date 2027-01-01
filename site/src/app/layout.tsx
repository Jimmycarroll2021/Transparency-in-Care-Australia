import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Inter_Tight, JetBrains_Mono, Public_Sans } from "next/font/google";
import "./globals.css";
import { shareCard } from "../lib/config";

const sans = Public_Sans({ variable: "--font-public-sans", subsets: ["latin"] });
const display = Inter_Tight({ variable: "--font-display-face", subsets: ["latin"] });
const mono = JetBrains_Mono({ variable: "--font-mono-face", subsets: ["latin"] });

const description = "Approved children's education and care services in Australia on one map, with the enforcement actions found in regulators' published registers.";

const title = "Childcare ratings, regulators' enforcement | Transparency in Care";

// The icons are the image files beside this one. The home page sets its own canonical address, so the 404 page names none.
export const metadata: Metadata = {
  title,
  description,
  metadataBase: new URL("https://transparencyincare.org"),
  // The address of an open service is not passed on to the next page or with the data files.
  referrer: "strict-origin",
  ...shareCard(title, description, "/"),
};

const structuredData = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: "Transparency in Care Australia",
  url: "https://transparencyincare.org/",
  inLanguage: "en-AU",
  description: "A non-commercial, public-interest map of approved children's education and care services in Australia, joined to published regulator enforcement actions.",
  publisher: {
    "@type": "Organization",
    name: "Transparency in Care Australia",
    url: "https://transparencyincare.org/",
    logo: "https://transparencyincare.org/apple-icon.png",
    email: "hello@transparencyincare.org",
    sameAs: ["https://github.com/Jimmycarroll2021/Transparency-in-Care-Australia"],
  },
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en-AU" className={`${sans.variable} ${display.variable} ${mono.variable} h-full antialiased`}>
      <body className="min-h-full">
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(structuredData) }} />
        {children}
      </body>
    </html>
  );
}
