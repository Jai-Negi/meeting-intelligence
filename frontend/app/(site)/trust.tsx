import { MarkIcon, Marker } from "../_components/ui/marker";

const CHECKED = ["Owners", "Due dates", "Weekdays and months", "Numbers"];

export function Trust() {
  return (
    <section id="marked" aria-labelledby="trust-title" className="bg-coral text-ink">
      <div className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8 lg:px-10 lg:py-20">
        <h2 id="trust-title" className="text-[1.125rem] font-bold tracking-[-0.005em] sm:text-[1.25rem]">
          What gets marked: anything the meeting never said
        </h2>

        <p className="mt-5 max-w-[16ch] text-[clamp(2.25rem,5vw+0.75rem,5rem)] leading-[1] font-[650] tracking-[-0.03em] text-balance sm:max-w-[22ch]">
          <span className="mb-2 block text-[1rem] leading-snug font-semibold tracking-normal">The app wrote:</span>
          Marcus will book the venue walkthrough
        </p>
        <p className="mt-2 text-[0.9375rem] font-semibold">
          Marcus is not named anywhere in the transcript.
        </p>

        <div className="mt-10 grid grid-cols-[minmax(0,1fr)] gap-x-14 gap-y-10 lg:grid-cols-12">
          <figure className="lg:col-span-6">
            <blockquote className="said rounded-[4px] bg-surface p-5 text-[1.25rem] leading-[1.6] sm:p-6">
              <span className="clock font-wrote mr-2 text-[0.8125rem] font-medium text-ink-soft">0:55</span>
              Someone also needs to book the venue walkthrough, before the end of the month.
            </blockquote>
            <figcaption className="mt-3 flex items-start gap-2 text-[0.9375rem] font-semibold">
              <MarkIcon kind="unsaid" className="mt-1" />
              What was said. No name, so the app flags the owner: Not said in the meeting.
            </figcaption>
          </figure>

          <div className="lg:col-span-6">
            <p className="max-w-[52ch] text-[1.0625rem] leading-[1.55]">
              The app looks up every owner and due date in the transcript, and every number, weekday and month in the
              action items, decisions and summary. If one never comes up, it gets a flag.
            </p>
            <ul className="mt-3 flex flex-wrap gap-x-2 gap-y-1.5" aria-label="What is checked">
              {CHECKED.map((c) => (
                <li key={c} className="rounded-[2px] border border-ink px-2.5 py-1 text-[0.9375rem] font-semibold">
                  {c}
                </li>
              ))}
            </ul>
            <p className="mt-4 max-w-[52ch] text-[1.0625rem] leading-[1.55]">
              A flag never removes anything. It is a prompt to look, and it can be wrong. No flag does not
              mean an item is right, so read the results against the transcript.
            </p>
            <div className="mt-6 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-[4px] bg-ground px-4 py-3 text-[0.9375rem]">
              <Marker kind="action" bare>
                <MarkIcon kind="action" className="mr-1.5" />
                Action
              </Marker>
              <Marker kind="decision" bare>
                <MarkIcon kind="decision" className="mr-1.5" />
                Decision
              </Marker>
              <span className="inline-flex items-center gap-1.5 font-semibold text-coral-ink">
                <MarkIcon kind="unsaid" />
                Not said in the meeting
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
