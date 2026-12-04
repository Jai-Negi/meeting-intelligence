import { Marker } from "../_components/ui/marker";
import { HIRING } from "./hiring-sample";

const LABEL = "text-[0.8125rem] font-semibold text-ink-soft";

export function Outputs() {
  const h = HIRING;
  return (
    <section id="outputs" aria-labelledby="outputs-title" className="bg-ground">
      <div className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8 lg:px-10 lg:py-20">
        <h2
          id="outputs-title"
          className="max-w-[24ch] text-[clamp(1.75rem,2vw+1rem,2.5rem)] leading-[1.08] font-[650] tracking-[-0.02em] text-balance"
        >
          Five write-ups from one recording
        </h2>
        <p className="mt-2 text-[0.9375rem] text-ink-soft">
          Pieces of another sample meeting, written by hand. Not output from your recordings.
        </p>

        <div className="mt-10 grid grid-cols-[minmax(0,1fr)] gap-x-14 gap-y-10 lg:grid-cols-12">
          <div className="flex flex-col gap-10 lg:col-span-7">
            <section aria-labelledby="f-summary">
              <h3 id="f-summary" className={LABEL}>Summary</h3>
              <p className="mt-1 max-w-[34ch] text-[clamp(1.25rem,1vw+1rem,1.625rem)] leading-[1.35] font-medium tracking-[-0.01em]">
                {h.summary}
              </p>
            </section>

            <section aria-labelledby="f-action" className="sm:ml-12">
              <h3 id="f-action" className={LABEL}>Action item</h3>
              <p className="mt-1 text-[1.0625rem] leading-[1.7] font-medium">
                <Marker kind="action">{h.action.description}</Marker>
              </p>
              <p className="mt-0.5 text-[0.9375rem] text-ink-soft">
                Owner: {h.action.owner}. Due: {h.action.due}
              </p>
            </section>

            <section aria-labelledby="f-timeline">
              <h3 id="f-timeline" className={LABEL}>Timeline</h3>
              <ol className="mt-3 space-y-2 border-l-2 border-ink pl-4 sm:hidden">
                {h.timeline.map((t) => (
                  <li key={t.time}>
                    <span className="clock block text-[0.8125rem] font-semibold text-ink-soft">{t.time}</span>
                    <span className="block text-[0.9375rem] leading-tight font-medium">{t.topic}</span>
                  </li>
                ))}
              </ol>
              <ol className="relative mt-6 hidden h-[3.75rem] max-w-[34rem] border-t-2 border-ink sm:block">
                {h.timeline.map((t) => (
                  <li
                    key={t.time}
                    className="absolute -top-[5px] max-w-[9rem] first:max-w-[10rem]"
                    style={{ left: `${(t.at / h.length) * 100}%` }}
                  >
                    <span aria-hidden="true" className="block size-2 bg-ink" />
                    <span className="clock mt-1 block text-[0.8125rem] font-semibold text-ink-soft">{t.time}</span>
                    <span className="block text-[0.9375rem] leading-tight font-medium">{t.topic}</span>
                  </li>
                ))}
              </ol>
            </section>
          </div>

          <div className="flex flex-col gap-10 lg:col-span-5 lg:pt-8">
            <section aria-labelledby="f-decision">
              <h3 id="f-decision" className={LABEL}>Decision</h3>
              <p className="mt-2 text-[clamp(1.5rem,1.6vw+1rem,2.25rem)] leading-[1.25] font-[650] tracking-[-0.02em]">
                <Marker kind="decision">{h.decision}</Marker>
              </p>
            </section>

            <section aria-labelledby="f-email">
              <h3 id="f-email" className={LABEL}>
                Follow-up email, drafted when you ask
              </h3>
              <div className="mt-2 rounded-[4px] border border-line bg-surface text-[0.9375rem]">
                <p className="border-b border-line px-4 py-2.5">
                  <span className="text-ink-soft">Subject </span>
                  <span className="font-semibold">{h.email.subject}</span>
                </p>
                <p className="px-4 py-3 whitespace-pre-line text-ink-soft">{h.email.body}</p>
              </div>
              <p className="mt-2 text-[0.8125rem] text-ink-soft">
                Check the names and dates before you send.
              </p>
            </section>
          </div>
        </div>
      </div>
    </section>
  );
}
