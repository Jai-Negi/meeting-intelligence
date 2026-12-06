import type { Flag, Summary as SummaryData } from "../../_lib/types";
import { FlagNote } from "../flag-note";
import { Section, SectionEmpty } from "./section";

type Props = { summary: SummaryData | null; flags: Flag[]; failedReason: string | undefined; unreadable?: number };

export function Summary({ summary, flags, failedReason, unreadable }: Props) {
  return (
    <Section id="summary" title="Summary">
      {summary ? (
        <>
          <p className="max-w-[70ch] text-[1.0625rem] leading-[1.7]">{summary.overview}</p>
          {summary.key_points.length > 0 && (
            <ul className="mt-3 max-w-[70ch] list-disc space-y-1.5 pl-5 marker:text-primary">
              {summary.key_points.map((p, i) => (
                <li key={i}>{p}</li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <SectionEmpty what="summary" failedReason={failedReason} unreadable={unreadable} none="No summary was produced." />
      )}
      {flags.map((f, i) => (
        <FlagNote key={`${f.code}-${i}`} flag={f} />
      ))}
    </Section>
  );
}
