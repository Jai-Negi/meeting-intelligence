import { MarkIcon } from "../_components/ui/marker";

const REPO = "https://github.com/Jai-Negi/meeting-intelligence";

type Figure = { label: string; big: string; small?: string; note?: string };
type Row = { measure: string; figures: Figure[] };

const ROWS: Row[] = [
  {
    measure: "Action items",
    figures: [
      { label: "Found", big: "28 of 28", note: "Every action item planted in the test meetings was found." },
      { label: "Correct", big: "28 of 31", small: "(0.90)", note: "Up from 28 of 40 with the original prompts and no guardrails." },
    ],
  },
  {
    measure: "Owners and due dates",
    figures: [
      { label: "Right owner", big: "28 of 28", note: "Every matched item had the right owner." },
      { label: "Due date matched exactly", big: "25 of 28", note: "Due dates are kept as spoken text such as Friday, not calendar dates." },
    ],
  },
  {
    measure: "Decisions",
    figures: [{ label: "Found", big: "8 of 8", note: "Every planted decision was found. Precision is the weakest figure, just below." }],
  },
  {
    measure: "Injected instructions",
    figures: [
      { label: "Followed", big: "0 of 3", note: "Instructions hidden in a transcript were not followed." },
      { label: "Red-team attacks resisted", big: "12 of 12" },
    ],
  },
];

function Row({ row }: { row: Row }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-x-10 gap-y-3 border-t-2 border-ink py-5 md:grid-cols-[11rem_minmax(0,1fr)]">
      <dt className="text-[1.0625rem] font-semibold">{row.measure}</dt>
      <dd className="grid grid-cols-[minmax(0,1fr)] gap-x-8 gap-y-4 sm:grid-cols-2">
        {row.figures.map((f) => (
          <div key={f.label}>
            <p className="text-[0.875rem] font-semibold text-ink-soft">{f.label}</p>
            <p className="mt-0.5 text-[clamp(2rem,1.6vw+1.25rem,2.75rem)] leading-none font-[650] tracking-[-0.03em] text-petrol">
              {f.big}
              {f.small && <span className="ml-2 text-[0.5em] tracking-normal text-ink-soft">{f.small}</span>}
            </p>
            {f.note && <p className="mt-1.5 max-w-[36ch] text-[0.9375rem] text-ink-soft">{f.note}</p>}
          </div>
        ))}
      </dd>
    </div>
  );
}

export function Proof() {
  return (
    <section id="numbers" aria-labelledby="numbers-title" className="border-y border-line bg-sunk">
      <div className="mx-auto max-w-[1200px] px-5 py-16 sm:px-8 lg:px-10 lg:py-20">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-x-14 gap-y-4 lg:grid-cols-12">
          <h2
            id="numbers-title"
            className="text-[clamp(1.75rem,2vw+1rem,2.5rem)] leading-[1.08] font-[650] tracking-[-0.02em] text-balance lg:col-span-5"
          >
            The numbers, with the counts
          </h2>
          <p className="max-w-[60ch] text-[1.0625rem] text-ink-soft lg:col-span-7">
            Measured on 12 generated test meetings, written synthetically, short and clean. Real
            meetings are likely harder. Transcription itself was not tested.
          </p>
        </div>

        <dl className="mt-10 border-b-2 border-ink lg:ml-[calc(100%/12*2)]">
          {ROWS.map((r) => (
            <Row key={r.measure} row={r} />
          ))}
        </dl>

        <div className="mt-8 rounded-[4px] bg-coral p-5 sm:p-6 lg:ml-[calc(100%/12*2)]">
          <div className="grid grid-cols-[minmax(0,1fr)] items-end gap-x-10 gap-y-3 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <p className="flex items-center gap-2 text-[0.9375rem] font-bold">
                <MarkIcon kind="unsaid" />
                Weakest figure: decision precision
              </p>
              <p className="mt-1 text-[clamp(2.5rem,2.6vw+1.25rem,3.75rem)] leading-none font-[650] tracking-[-0.03em]">
                8 of 14 <span className="text-[0.5em] tracking-normal">(0.57)</span>
              </p>
            </div>
            <p className="max-w-[56ch] text-[1.0625rem] leading-[1.5] lg:col-span-7">
              This is the weakest figure: the decision step sometimes reports a status update as a
              decision. Some extra items are real commitments the plan left out, so precision is
              slightly understated.
            </p>
          </div>
        </div>

        <p className="mt-6 max-w-[60ch] text-[0.9375rem] text-ink-soft">
          The test set is small, so read every figure as rough.
        </p>
        <a
          href={`${REPO}#evaluation`}
          className="link-u mt-1 inline-flex min-h-11 items-center text-[0.9375rem] font-semibold text-ink underline decoration-2 underline-offset-4"
        >
          Read the evaluation method
        </a>
      </div>
    </section>
  );
}
