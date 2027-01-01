import type { Metadata } from "next";
import { Doc, Out, Section } from "../doc";
import { CORRECTIONS_EMAIL, shareCard } from "../../lib/config";

const title = "Privacy | Transparency in Care Australia";
const description = "What this site does and does not receive about its visitors, what happens to an email, and how people's names are kept out of the records.";

export const metadata: Metadata = {
  title,
  description,
  alternates: { canonical: "/privacy" },
  ...shareCard(title, description, "/privacy"),
};

export default function Privacy() {
  return (
    <Doc
      title="Privacy"
      lead={
        <p>
          This site sets no cookies and has no accounts and no forms. Cloudflare, which hosts it, measures visits. The only personal information the project asks
          for is what you choose to put in an email.
        </p>
      }
    >
      <Section id="browser" title="What stays in your browser">
        <p>
          The site does not use cookies or your browser&apos;s storage. Search runs in your browser: the words you type are not sent to the project or to
          Cloudflare.
        </p>
        <p>
          When you open a service, its approval number goes into the page address, after a question mark, so that you can share or return to it. Your browser
          keeps that address in its history, as it does for any page.
        </p>
      </Section>

      <Section id="cloudflare" title="What Cloudflare handles">
        <p>
          The site is a set of plain files on Cloudflare. The project runs no server behind it and keeps no visitor log of its own. Cloudflare handles every
          request your browser makes here. Its <Out href="https://www.cloudflare.com/privacypolicy/">privacy policy</Out> says that what it processes can include
          IP addresses and information about systems and traffic.
        </p>
        <p>
          Cloudflare also adds its visit counter, Cloudflare Web Analytics, to each page. Your browser loads a script from{" "}
          <span className="[overflow-wrap:anywhere]">static.cloudflareinsights.com</span>, which sends Cloudflare details such as the page address, your browser
          version and how long the page took to load. The project can see the results by page, country, referring site, device type, browser and operating system.
          Cloudflare says that Web Analytics{" "}
          <Out href="https://developers.cloudflare.com/web-analytics/about/">does not collect or use visitors&apos; personal data</Out>.
        </p>
        <p>
          Loading or reloading an address that names a service sends the whole address to Cloudflare, as any request does. The visit counter is also told when
          the address changes. Cloudflare says that the counter{" "}
          <Out href="https://developers.cloudflare.com/web-analytics/faq/">does not log the part after the question mark</Out>.
        </p>
        <p>
          If a page here fails to load, some browsers send Cloudflare an error report, at <span className="[overflow-wrap:anywhere]">a.nel.cloudflare.com</span>.
        </p>
        <p>The pages load nothing from any other company: no advertising, and no outside fonts or maps.</p>
      </Section>

      <Section id="email" title="If you email the project">
        <p>
          An email to <Out href={`mailto:${CORRECTIONS_EMAIL}`}>{CORRECTIONS_EMAIL}</Out> gives the project your address and whatever you write. It is used to
          check the record you ask about and to answer you. A full copy may be kept privately as evidence of that check.
        </p>
        <p>
          If you write about a record, your name, your address and your words are not put in the public repository. It keeps the date, your role (for example,
          a provider) and a checksum of the email, without saying which record you wrote about. Fixing a record is public, though: the change to the code or the
          data can show which record was wrong, by its approval number. A reply from a regulator about permission to use its register is different: its sender
          line and wording may be kept in the repository as evidence.
        </p>
        <p>
          The public list of corrections never names a service, a provider or a person. Please leave out the names and details of children, families and staff.
        </p>
      </Section>

      <Section id="names" title="People's names in the registers">
        <p>
          Some services and providers trade under a person&apos;s own name. Where a provider&apos;s name may be a person&apos;s, or a service&apos;s name is found to
          give a person&apos;s full name or the name of the person who holds its approval, the site shows &quot;Name withheld&quot; and keeps the approval number,
          rating and actions. Other business names are shown, including some centres named in honour of someone. Street addresses are never shown.
        </p>
        <p>
          The check is automatic and can miss a name. If you find a person named here, or any other mistake, the <Out href="/corrections">corrections page</Out>{" "}
          says how to tell us. We aim to answer within 48 hours.
        </p>
      </Section>

      <Section id="links" title="Links to other sites">
        <p>Links to regulators, StartingBlocks and the project&apos;s code on GitHub leave this site. This page does not cover what those sites collect.</p>
      </Section>
    </Doc>
  );
}
