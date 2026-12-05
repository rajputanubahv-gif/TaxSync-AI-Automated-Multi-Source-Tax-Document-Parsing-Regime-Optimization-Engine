import { useMemo, useState } from "react";
import { Badge, Icon, PageHeader, SectionTitle, Sheet } from "../components/ui.jsx";
import { HELP } from "../help.js";
import { useT } from "../i18n.jsx";

const IDS = ["start", "badges", "glossary", "faq", "dates", "privacy", "keys"];

/* the user manual inside the app (Week 8): steps, badges, glossary, questions, last dates, privacy, shortcuts */
export default function Help({ go }) {
  const { lang } = useT();
  const h = HELP[lang] || HELP.en;
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const match = (...parts) => !needle || parts.join(" ").toLowerCase().includes(needle);
  const glossary = useMemo(() => h.glossary.filter(([a, b]) => match(a, b)), [h, needle]);
  const faq = useMemo(() => h.faq.filter(([a, b]) => match(a, b)), [h, needle]);
  const jump = (id) => document.getElementById(`help-${id}`)?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <div className="space-y-10">
      <PageHeader title={h.title} sub={h.sub} />

      <nav aria-label={h.title} className="-mt-4 flex flex-wrap gap-2">
        {IDS.map((id) => (
          <button key={id} onClick={() => jump(id)}
                  className="rounded-full border border-rule-strong bg-sheet px-3 py-1 text-sm text-ink-soft transition hover:bg-sheet-2 hover:text-ink">
            {h.toc[id]}
          </button>
        ))}
      </nav>

      <section id="help-start" className="scroll-mt-20">
        <SectionTitle>{h.toc.start}</SectionTitle>
        <ol className="grid gap-3 md:grid-cols-2">
          {h.steps.map(([title, body], i) => (
            <li key={title} className={`flex gap-4 rounded-xl border border-rule bg-sheet p-5 shadow-card ${i === h.steps.length - 1 && h.steps.length % 2 ? "md:col-span-2" : ""}`}>
              <span className="num grid h-8 w-8 shrink-0 place-items-center rounded-full bg-primary text-sm font-semibold text-primary-ink">{i + 1}</span>
              <div className="min-w-0">
                <p className="font-semibold">{title}</p>
                <p className="mt-1 text-sm leading-relaxed text-ink-soft">{body}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section id="help-badges" className="scroll-mt-20">
        <SectionTitle>{h.toc.badges}</SectionTitle>
        <Sheet className="divide-y divide-rule">
          {Object.entries(h.badges).map(([k, text]) => (
            <div key={k} className="grid gap-2 px-5 py-3 sm:grid-cols-[160px_1fr] sm:items-center">
              <span><Badge status={k} /></span>
              <p className="text-sm text-ink-soft">{text}</p>
            </div>
          ))}
        </Sheet>
      </section>

      <div className="sticky top-16 z-10 -mx-1 bg-paper/90 px-1 py-2 backdrop-blur">
        <label className="relative block max-w-md">
          <span className="sr-only">{h.search}</span>
          <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-soft" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={h.search}
                 className="w-full rounded-md border border-rule-strong bg-sheet py-2 pl-9 pr-3 text-sm" />
        </label>
      </div>

      <section id="help-glossary" className="scroll-mt-20">
        <SectionTitle>{h.toc.glossary}</SectionTitle>
        {glossary.length > 0 && (
          <Sheet className="grid gap-px overflow-hidden bg-rule md:grid-cols-2">
            {glossary.map(([term, text]) => (
              <div key={term} className="bg-sheet px-5 py-4">
                <p className="font-semibold">{term}</p>
                <p className="mt-1 text-sm leading-relaxed text-ink-soft">{text}</p>
              </div>
            ))}
            {glossary.length % 2 === 1 && <div aria-hidden className="hidden bg-sheet md:block" />}
          </Sheet>
        )}
      </section>

      <section id="help-faq" className="scroll-mt-20">
        <SectionTitle>{h.toc.faq}</SectionTitle>
        {faq.length > 0 && (
          <Sheet className="divide-y divide-rule">
            {faq.map(([question, answer]) => (
              <details key={question} className="group px-5 py-4" open={!!needle}>
                <summary className="flex cursor-pointer list-none items-start justify-between gap-4 font-medium">
                  {question}
                  <Icon name="plus" className="mt-0.5 h-4 w-4 shrink-0 text-ink-soft transition group-open:rotate-45" />
                </summary>
                <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-soft">{answer}</p>
              </details>
            ))}
          </Sheet>
        )}
        {!glossary.length && !faq.length && <p className="text-sm text-ink-soft">{h.nothing}</p>}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <section id="help-dates" className="scroll-mt-20">
          <SectionTitle>{h.toc.dates}</SectionTitle>
          <Sheet className="p-5">
            <dl className="divide-y divide-rule text-sm">
              {h.dates.map(([d, text]) => (
                <div key={d} className="grid gap-1 py-2.5 sm:grid-cols-[140px_1fr]">
                  <dt className="num font-semibold">{d}</dt><dd className="text-ink-soft">{text}</dd>
                </div>
              ))}
            </dl>
            <button onClick={() => go("settings")} className="mt-3 inline-flex items-center gap-1.5 text-sm font-medium text-primary underline-offset-2 hover:underline">
              <Icon name="mail" className="h-4 w-4" />{h.datesNote}
            </button>
          </Sheet>
        </section>

        <section id="help-privacy" className="scroll-mt-20">
          <SectionTitle>{h.toc.privacy}</SectionTitle>
          <Sheet className="p-5">
            <ul className="space-y-2.5 text-sm">
              {h.privacy.map((p) => (
                <li key={p} className="flex gap-2.5"><Icon name="shield" className="mt-0.5 h-4 w-4 shrink-0 text-verified" /><span className="text-ink-soft">{p}</span></li>
              ))}
            </ul>
          </Sheet>
        </section>
      </div>

      <section id="help-keys" className="scroll-mt-20">
        <SectionTitle>{h.toc.keys}</SectionTitle>
        <Sheet className="divide-y divide-rule">
          {h.keys.map(([k, text]) => (
            <div key={k} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-sm">
              <kbd className="rounded border border-rule-strong bg-sheet-2 px-2 py-0.5 font-sans text-xs">{k}</kbd>
              <span className="text-ink-soft">{text}</span>
            </div>
          ))}
        </Sheet>
      </section>
    </div>
  );
}
