import type { ReactNode } from "react";

/** Frame for the written pages: one reading column, with the way back to the map. */
export function Doc({ title, lead, children }: { title: string; lead: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-[720px] px-5 py-8 text-[16px] leading-relaxed text-chalk/90 md:py-14">
      <nav aria-label="Site" className="flex flex-wrap gap-x-5 text-[14px]">
        {[
          ["/", "Map"],
          ["/method", "Method"],
          ["/corrections", "Corrections"],
          ["/about", "About"],
          ["/privacy", "Privacy"],
        ].map(([href, label]) => (
          <a key={href} href={href} aria-current={label === title ? "page" : undefined} className="py-2 text-ember underline-offset-4 hover:underline aria-[current=page]:text-chalk">
            {label}
          </a>
        ))}
      </nav>
      <main>
        <h1 className="mt-8 font-display text-[34px] leading-[1.05] font-semibold tracking-tight text-chalk md:text-[44px]">{title}</h1>
        <div className="mt-4 text-[18px] leading-snug text-chalk">{lead}</div>
        {children}
      </main>
      <footer className="mt-14 border-t border-edge pt-5 text-[14px] text-mist">
        Transparency in Care Australia. An independent, non-commercial project, not affiliated with any government agency or regulator.
      </footer>
    </div>
  );
}

export function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="mt-10 space-y-3">
      <h2 id={id} className="font-display text-[22px] leading-tight font-semibold text-chalk">
        {title}
      </h2>
      {children}
    </section>
  );
}

export function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} className="text-ember underline underline-offset-4 hover:no-underline">
      {children}
    </a>
  );
}
