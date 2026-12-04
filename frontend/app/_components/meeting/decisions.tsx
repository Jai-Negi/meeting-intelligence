import type { Decision, Flag, Segment } from "../../_lib/types";
import { ItemRow } from "./item-row";
import { Section, SectionEmpty } from "./section";
import type { SourceKind, SourceView } from "./use-source";

type Props = {
  decisions: Decision[];
  flags: Map<number, Flag[]>;
  failedReason: string | undefined;
  unreadable?: number;
  segments: Segment[];
  viewFor: (kind: SourceKind, index: number) => SourceView | null;
  onSource: (index: number, text: string) => void;
  onOpenTranscript: (index: number) => void;
  reveal: boolean;
  /** How many action items came first, so the stagger carries on from them. */
  offset: number;
};

export function Decisions({ decisions, flags, failedReason, unreadable, segments, viewFor, onSource, onOpenTranscript, reveal, offset }: Props) {
  return (
    <Section id="decisions" title="Decisions" count={decisions.length}>
      {decisions.length === 0 && (
        <SectionEmpty what="decisions" failedReason={failedReason} unreadable={unreadable} none="No decisions were found in this meeting." />
      )}
      <ul className="a-items">
        {decisions.map((d, index) => (
          <ItemRow
            key={index}
            id={`decision-${index}`}
            kind="decision"
            text={d.decision}
            columns="grid-cols-[1.25rem_minmax(0,1fr)] @xl:grid-cols-[1.25rem_minmax(0,1fr)_auto]"
            flags={flags.get(index) ?? []}
            source={viewFor("decision", index)}
            segments={segments}
            onSource={() => onSource(index, d.decision)}
            onOpenTranscript={() => onOpenTranscript(index)}
            delay={reveal && offset + index < 6 ? (offset + index) * 60 : undefined}
          >
            {d.context && (
              <p className="col-start-2 row-start-2 text-[0.9375rem] text-ink-soft [overflow-wrap:anywhere]">{d.context}</p>
            )}
          </ItemRow>
        ))}
      </ul>
    </Section>
  );
}
