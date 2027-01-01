import type { Metadata } from "next";
import { Doc, Out, Section } from "../doc";
import { shareCard } from "../../lib/config";

const title = "About | Transparency in Care Australia";
const description = "What this site is, what it shows about approved childcare services, what it does not tell you, and how to have a record corrected.";

export const metadata: Metadata = {
  title,
  description,
  alternates: { canonical: "/about" },
  ...shareCard(title, description, "/about"),
};

export default function About() {
  return (
    <Doc
      title="About"
      lead={
        <p>
          Transparency in Care Australia is an independent, non-commercial, public-interest website. It brings together official records of approved
          children&apos;s education and care services: their quality ratings, and enforcement actions that regulators have published.
        </p>
      }
    >
      <Section id="shows" title="What it shows">
        <p>
          The <Out href="/">map</Out> shows most of the approved services on the National Registers, each at the centre of its suburb, and a few that an enforcement register names but the current
          National Registers do not. A service&apos;s record gives its quality rating where one is
          published, and the enforcement actions found in the registers this site collects. Each action links to the regulator&apos;s own record.
        </p>
        <p>
          Not every service or register is covered. The <Out href="/method">method page</Out> gives the sources, the date each was copied, how actions are
          matched to services, and what is missing.
        </p>
      </Section>

      <Section id="why" title="Why it exists">
        <p>
          Regulators publish selected enforcement actions on their own websites, each in its own format. This site brings together the records it collects, so
          that a parent, a journalist or a researcher can check a service quickly.
        </p>
      </Section>

      <Section id="limits" title="What it does not tell you">
        <p className="border-l-2 border-ember pl-4 text-chalk">
          No action listed is not evidence that a service is safe. It means only that none was found in the registers collected here.
        </p>
        <p>
          There are no scores and no rankings, and the site makes no findings of its own. Regulators publish different things for different lengths of time, so
          states cannot be compared.
        </p>
      </Section>

      <Section id="who" title="Who is behind it">
        <p>
          This is a volunteer project. It is not run by a government agency or a regulator, and it sells nothing. The code is in a{" "}
          <Out href="https://github.com/Jimmycarroll2021/Transparency-in-Care-Australia">public repository</Out>.
        </p>
        <p>
          State and territory regulatory authorities approve services and rate them. The exception is the Excellent rating, which the Australian Children&apos;s
          Education and Care Quality Authority (ACECQA) awards. ACECQA publishes approvals and ratings in the National Registers. It has given written permission
          for this non-commercial use of them, which is not an endorsement.
        </p>
      </Section>

      <Section id="names" title="People's names">
        <p>
          A business name is shown. Where a provider&apos;s name may be a person&apos;s, or a service&apos;s name is found to give a person&apos;s full name, the
          site shows &quot;Name withheld&quot; and keeps the approval number, rating and actions. The{" "}
          <Out href="/privacy">privacy page</Out> says more, and covers visitors to this site.
        </p>
      </Section>

      <Section id="wrong" title="If something is wrong">
        <p>
          The <Out href="/corrections">corrections page</Out> says how to report a wrong record, what happens next, and which corrections have been made. We aim
          to answer within 48 hours.
        </p>
      </Section>
    </Doc>
  );
}
