import type { Metadata } from "next";
import { Doc, Out, Section } from "../doc";
import { copySaved, fmtDate, registerStale } from "../../lib/data";
import { mappedServicesWithActions, meta, namesWithheld, registerCount, type RegisterCount } from "../../lib/build-data";
import { REGISTERS } from "../../lib/registers";
import { shareCard } from "../../lib/config";

const title = "Method | Transparency in Care Australia";
const description = "Where the ratings and enforcement actions on this site come from, how they are matched to childcare services or providers, and what is missing.";

export const metadata: Metadata = {
  title,
  description,
  alternates: { canonical: "/method" },
  ...shareCard(title, description, "/method"),
};

const n = (x: number) => x.toLocaleString("en-AU");

function matchedHow(c: RegisterCount) {
  if (c.byName === 0) return "Matched by approval number.";
  if (c.byName === c.actions) return "Matched by name only, so not confirmed.";
  return `${n(c.actions - c.byName)} matched by approval number, ${n(c.byName)} by name only and not confirmed.`;
}

export default function Method() {
  const acc = meta.actions_accounting;
  const notDrawn = meta.services_in_register - meta.services_placed_in_register;
  const former = meta.services_placed - meta.services_placed_in_register;
  const rows: [number, string][] = [
    [acc.on_mapped_services, `listed on ${n(mappedServicesWithActions)} services on the map`],
    [acc.provider_only_mapped, "name a provider, and either no service or one this site could not match to the current National Registers; the provider's services here give the number"],
    [acc.provider_only_not_mapped, "name a provider that has no service on this site, most of them no longer on the National Registers; not shown"],
    [acc.not_tied, "could not be tied to one service or provider; not shown"],
    [acc.on_services_off_map, "listed on services that are on the National Registers but not on the map; search finds them"],
    [acc.on_services_not_shown, "belong to services that are not on the current National Registers and could not be placed on the map; not shown"],
    [acc.withheld, "withheld while a record is checked; not shown"],
  ];
  return (
    <Doc
      title="Method"
      lead={
        <p>
          Every rating and action here is copied from a public register, with the date it was copied. Of the {n(meta.actions_read)} published actions in this site&apos;s
          table, {n(acc.on_mapped_services + acc.on_services_off_map)} are listed on a service. The rest are accounted for below.
        </p>
      }
    >
      <Section id="services" title="Services and ratings come from the National Registers">
        <p>
          State and territory regulatory authorities approve services and rate them. The exception is the Excellent rating, which the Australian
          Children&apos;s Education and Care Quality Authority (ACECQA) awards. ACECQA publishes approvals and ratings in the <Out href="https://www.acecqa.gov.au/resources/national-registers">National Registers</Out>. ACECQA is not a
          regulator, and its permission to use the data is not an endorsement. {meta.captured.ratings_checked && `The National Registers were last checked on ${fmtDate(meta.captured.ratings_checked)}. `}
          The copy used here was saved on {fmtDate(meta.captured.ratings)}.{meta.captured.ratings_checked && " A check that finds no new version saves no new copy."}
        </p>
        <p>
          A rated service shows its overall rating and the rating of each of the seven quality areas, as the National Registers print them. The national standard
          changed on <Out href="https://www.acecqa.gov.au/latest-news/2018-nqs-commences">1 February 2018</Out>, and a rating issued before then says so. One issued
          soon after may come from a visit made before the change. Earlier ratings are not shown.
        </p>
        <p>
          {n(meta.services_placed_in_register)} of the {n(meta.services_in_register)} services on the register are on the map, each at the centre of its suburb.
          The other {n(notDrawn)} have no suburb on the register, or one that does not match an Australian Bureau of Statistics suburb name, so they are not drawn.
          Search finds them, and each says that it is not on the map.
          {former > 0 && ` The map also shows ${n(former)} services that a regulator's enforcement register names but the current National Registers do not.`}
        </p>
      </Section>

      <Section id="registers" title="Actions come from eight enforcement registers">
        <p>
          Regulators publish different things for different lengths of time, so these numbers cannot be compared. Each is the number of actions listed on mapped
          services, whatever their date.
        </p>
        <ul className="divide-y divide-edge border-y border-edge">
          {REGISTERS.map((r) => {
            const c = registerCount(r.code);
            return (
              <li key={r.code} data-register={r.code} className="py-4">
                <h3 className="font-semibold">
                  <Out href={r.url}>{r.name}</Out>
                </h3>
                <p className="mt-1">
                  {n(c.actions)} action{c.actions === 1 ? "" : "s"} on {n(c.services)} service{c.services === 1 ? "" : "s"}
                  {c.first && c.last && `, dated ${fmtDate(c.first)} to ${fmtDate(c.last)}`}
                  {c.undated > 0 && ` (${n(c.undated)} with no date published)`}. {matchedHow(c)}
                </p>
                <p className="mt-1 text-[15px] text-mist">
                  Copy saved {copySaved(meta, r.code)}
                  {registerStale(meta, r.code) && <span className="text-ember">, not refreshed since</span>}. {r.how}
                </p>
                {r.credit && <p className="mt-1 text-[15px] [overflow-wrap:anywhere] text-mist">{r.credit}</p>}
              </li>
            );
          })}
        </ul>
        <p>The Northern Territory is not collected yet.</p>
      </Section>

      <Section id="matching" title="An action is matched by approval number where one is printed">
        <p>
          If the register prints a service approval number, the action is matched by that number. A number printed short is filled out with leading zeros. If it
          prints no number, the action is matched by name only when exactly one service fits. Those matches are marked &quot;matched by name only&quot; and are
          not confirmed.
        </p>
        <p>
          A printed number is not accepted in two cases: when a state&apos;s register prints it for a service in another state, and when the postcode printed
          beside it differs from the service&apos;s and nothing else printed agrees: at least one of the service name and the provider number must be printed,
          and neither matches (a name counts as matching when it is the same or closely alike). Those actions are not listed on any service or provider.
        </p>
        <p>If no service fits, or more than one could, the action is not listed on any service.</p>
        <p>
          A number can point to the wrong service. On 15 December 2026 a check of every listed action found five that did. For two, this site had filled out a
          number printed short. For three, the register printed another service&apos;s number. All five were taken off the site. The two cases above were added
          because of them.
        </p>
        <p>
          A service can change hands. Where an action is dated before the approval was last transferred, the record says that it may
          have been issued to an earlier provider.
        </p>
      </Section>

      <Section id="accounting" title={`Where the ${n(meta.actions_read)} actions went`}>
        <p>
          Each action in the table is counted once. A line printed twice, with the same service, date, type and reason, counts as one. Four older entries on the
          Tasmanian page name a provider but print no service number. They are not in the table yet.
        </p>
        <dl className="divide-y divide-edge border-y border-edge">
          {rows
            .filter(([count]) => count > 0)
            .map(([count, text]) => (
              <div key={text} className="grid grid-cols-[4.5rem_minmax(0,1fr)] gap-3 py-2.5">
                <dt className="text-right font-semibold tabular-nums">{n(count)}</dt>
                <dd>{text}</dd>
              </div>
            ))}
        </dl>
      </Section>

      <Section id="reading" title="What the counts and colours mean">
        <p>
          The map colours a service when an action was issued in the 24 months from {fmtDate(meta.window?.start ?? null)} to {fmtDate(meta.window?.end ?? null)}.
          The date is the issue date, or the date of effect in the Australian Government register. Older and undated actions are listed on the service&apos;s record but not counted.
        </p>
        <p>
          Each action carries a common type name, so that registers with different wording can be read together. The regulator&apos;s record, linked beside it, has
          the exact wording. A compliance notice, a prosecution and a conviction are different things.
        </p>
        <p>
          A suspension is listed under its issue date. Where this site has read its period from the register, the record shows it as printed: a start and an end date, or for the
          Australian Capital Territory a length and a start date, from which this site works out no end date. Where no period was read, the record says so. No
          record here says whether a suspension is still in force.
        </p>
        <p className="border-l-2 border-ember pl-4 text-chalk">
          No action listed is not evidence that a service is safe. It means only that none was found in the registers collected here.
        </p>
      </Section>

      <Section id="reasons" title="Why the regulator acted">
        <p>
          Where a register gives a reason, it is shown beside the action. Some entries describe what happened: those words are quoted as printed. Others, including
          most from New South Wales and Victoria, only list the laws. Each law is shown with the number the register prints and a short plain-English label written for
          this site. Where the register prints a heading that is not that law&apos;s own, the printed heading is shown in quotation marks instead. The label says what
          the law is about. It does not say what happened.
        </p>
        <p>
          &quot;Section&quot; means a section of the Education and Care Services National Law, and &quot;Regulation&quot; one of the National Regulations.
        </p>
        <p>
          Western Australia&apos;s register prints no reasons. South Australia does not license its text for reuse, so its entries show the laws cited, with the
          number alone where there is no label, and not the register&apos;s own text. Where an entry&apos;s text may identify a person, it is left out and the record
          says so.
        </p>
        <p>
          &quot;Has it been fixed?&quot; gives an outcome, in this site&apos;s words, where the register entry prints one. So far only entries from South Australia and
          Tasmania do. On a compliance notice, compliance direction or emergency action notice with none printed, the record says that the entry does not say. That
          does not mean the problem remains. Where an entry&apos;s text is left out because it may identify a person, the record leaves this question out too, unless
          this site has recorded the outcome separately.
        </p>
      </Section>

      <Section id="names" title="People's names">
        <p>
          Some services and providers trade under a person&apos;s own name. Where a provider&apos;s name may be a person&apos;s, or a service&apos;s name is found to
          give a person&apos;s full name or the name of the person who holds its approval, the site shows &quot;Name withheld&quot; and keeps the approval number,
          rating and actions. That applies to the names of {n(namesWithheld)} of the {n(meta.services_placed)} services on the map. Other business names are shown,
          including some that hold a first name alone and some centres named in honour of someone. The check is automatic and can miss a name. Street addresses are
          never shown.
        </p>
      </Section>

      <Section id="check" title="Check it yourself">
        <p>
          Open a service, follow &quot;Primary record&quot; beside the action, and compare. The code, the saved register copies and the reasons for each decision are in
          the <Out href="https://github.com/Jimmycarroll2021/Transparency-in-Care-Australia">public repository</Out>. The regulator&apos;s register is always the
          record; this site is a copy. If the two differ, <Out href="/corrections">tell us</Out>.
        </p>
      </Section>
    </Doc>
  );
}
