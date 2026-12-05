import { Icon, SectionTitle, Sheet } from "./ui.jsx";

// colour = meaning: green money back / match, red tax due, amber check, blue advice
const TONE = { primary: "text-primary", good: "text-verified", bad: "text-danger", warn: "text-suggest", info: "text-auto" };

export default function Insights({ items, title }) {
  if (!items.length) return null;
  return (
    <section>
      {title && <SectionTitle>{title}</SectionTitle>}
      <Sheet className="grid gap-px overflow-hidden bg-rule md:grid-cols-2">
        {items.map((it, i) => (
          <div key={i} className={`flex gap-3.5 bg-sheet px-5 py-4 ${items.length % 2 && i === items.length - 1 ? "md:col-span-2" : ""}`}>
            <Icon name={it.icon} className={`mt-0.5 h-5 w-5 shrink-0 ${TONE[it.tone]}`} />
            <div className="min-w-0">
              <p className="font-semibold leading-snug">{it.title}</p>
              <p className="mt-1 text-sm leading-relaxed text-ink-soft">{it.body}</p>
            </div>
          </div>
        ))}
      </Sheet>
    </section>
  );
}
