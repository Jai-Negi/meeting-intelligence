"use client";

import { useEffect, useState } from "react";

import { goTo } from "../../_lib/goto";

type Item = { id: string; label: string; count?: number | null };

type Props = {
  items: Item[];
  /** On a narrow screen the transcript is a view of its own. */
  onTranscript: () => void;
};

/** Sticky in-page links with counts. The current section is marked as you scroll. */
export function SectionNav({ items, onTranscript }: Props) {
  const [current, setCurrent] = useState(items[0]?.id ?? "");
  const key = items.map((i) => i.id).join(",");

  useEffect(() => {
    const seen = new Map<string, boolean>();
    const ids = key.split(",");
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) seen.set(e.target.id, e.isIntersecting);
        const first = ids.find((id) => seen.get(id));
        if (first) setCurrent(first);
      },
      { rootMargin: "-72px 0px -60% 0px" },
    );
    ids.forEach((id) => {
      const el = document.getElementById(id);
      if (el) io.observe(el);
    });
    return () => io.disconnect();
  }, [key]);

  return (
    <nav aria-label="Sections of this meeting" className="a-nav-bar">
      <ul className="a-strip">
        {items.map((i) => (
          <li key={i.id}>
            <a
              href={`#${i.id}`}
              aria-current={current === i.id ? "location" : undefined}
              onClick={(e) => {
                e.preventDefault();
                setCurrent(i.id);
                goTo(i.id);
              }}
              className="a-chip"
            >
              {i.label}
              {i.count !== undefined && <span className="a-chip-n clock">{i.count === null ? "-" : i.count}</span>}
            </a>
          </li>
        ))}
        <li className="lg:hidden">
          <button type="button" onClick={onTranscript} data-transcript-chip className="a-chip">
            Transcript
          </button>
        </li>
      </ul>
    </nav>
  );
}
