import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Inter_Tight, JetBrains_Mono, Public_Sans } from "next/font/google";
import "./globals.css";

const sans = Public_Sans({ variable: "--font-public-sans", subsets: ["latin"] });
const display = Inter_Tight({ variable: "--font-display-face", subsets: ["latin"] });
const mono = JetBrains_Mono({ variable: "--font-mono-face", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Transparency in Care Australia",
  description: "Approved children's education and care services in Australia on one map, with the enforcement actions found in regulators' published registers.",
  metadataBase: new URL("https://transparencyincare.org"),
  alternates: { canonical: "/" },
  robots: { index: true, follow: true },
  openGraph: {
    type: "website",
    url: "/",
    siteName: "Transparency in Care Australia",
    title: "Transparency in Care Australia",
    description: "Approved children's education and care services in Australia on one map, with the enforcement actions found in regulators' published registers.",
    locale: "en_AU",
  },
  twitter: {
    card: "summary",
    title: "Transparency in Care Australia",
    description: "Approved children's education and care services in Australia on one map, with the enforcement actions found in regulators' published registers.",
  },
};

const structuredData = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: "Transparency in Care Australia",
  url: "https://transparencyincare.org/",
  inLanguage: "en-AU",
  description: "A non-commercial, public-interest map of approved children's education and care services in Australia, joined to published regulator enforcement actions.",
  publisher: { "@type": "Organization", name: "Transparency in Care Australia", email: "hello@transparencyincare.org" },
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
