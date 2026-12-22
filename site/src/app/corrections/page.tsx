import type { Metadata } from "next";
import { Doc, Out, Section } from "../doc";
import { CORRECTIONS_EMAIL, shareCard } from "../../lib/config";
import { CORRECTIONS_LOG, CORRECTIONS_SINCE } from "../../lib/corrections";
import { fmtDate } from "../../lib/data";
import { meta } from "../../lib/build-data";

const title = "Corrections | Transparency in Care Australia";
const description = "How to report a wrong record, when to expect an answer, and every correction made to this site.";

export const metadata: Metadata = {
  title,
  description,
  alternates: { canonical: "/corrections" },
  ...shareCard(title, description, "/corrections"),
};

export default function Corrections() {
  return (
    <Doc
      title="Corrections"
      lead={
        <p>
          If a record here is wrong, email <Out href={`mailto:${CORRECTIONS_EMAIL}?subject=Correction%20or%20reply`}>{CORRECTIONS_EMAIL}</Out>. We aim to answer
          within 48 hours.
        </p>
      }
    >
      <Section id="send" title="What to send">
        <ul className="list-disc space-y-1 pl-5">
          <li>The service approval number (SE-) or provider approval number (PR-).</li>
          <li>The action or rating you mean, with its type and date as shown here.</li>
          <li>What is wrong with it.</li>
        </ul>
        <p>Please leave out the names and details of children, families and staff.</p>
      </Section>

      <Section id="next" title="What happens next">
        <ol className="list-decimal space-y-2 pl-5">
          <li>We check the record against the regulator&apos;s own register.</li>
          <li>If it was matched to the wrong service, copied wrongly, or has since been changed or removed by the regulator, we correct it.</li>
          <li>If that cannot be done the same day, the record comes off the site while it is fixed.</li>
          <li>
            If it matches the register, it stays, and we tell you so. Only the regulator can change its own register, so a dispute about the action itself needs to
            go to them.
          </li>
        </ol>
      </Section>

      <Section id="reply" title="Right of reply">
        <p>A provider named here can send a reply to the same address. The site cannot show a reply beside a record yet.</p>
      </Section>

      <Section id="log" title="Corrections made">
        <p>
          Since {fmtDate(CORRECTIONS_SINCE)}. Services are not named, because that would publish a withdrawn record again. Published actions withheld at the moment:{" "}
          {meta.actions_withheld ?? 0}.
        </p>
        <ul className="divide-y divide-edge border-y border-edge">
          {CORRECTIONS_LOG.map((c) => (
            <li key={c.what} className="py-4">
              <p className="text-[14px] text-mist">
                <time dateTime={c.date}>{fmtDate(c.date)}</time>
              </p>
              <p className="mt-1">{c.what}</p>
              <p className="mt-1 text-[15px] text-mist">{c.why}</p>
            </li>
          ))}
        </ul>
        <p>
          How records are collected and matched is on the <Out href="/method">method page</Out>.
        </p>
      </Section>
    </Doc>
  );
}
