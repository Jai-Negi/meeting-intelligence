import type { ReactNode } from "react";

import { BinIcon, ChipIcon, ServerIcon } from "./data-icons";

const ITEMS: { icon: ReactNode; text: string }[] = [
  { icon: <ServerIcon />, text: "Audio is saved on the server that runs the app." },
  { icon: <ChipIcon />, text: "Analysis runs on the operator's chosen provider, or fully local." },
  { icon: <BinIcon />, text: "Whoever runs it can delete a meeting and its recording." },
];

export function Data() {
  return (
    <section id="data" aria-labelledby="data-title" className="bg-ground">
      <div className="mx-auto max-w-[1200px] px-5 py-14 sm:px-8 lg:px-10 lg:py-20">
        <h2 id="data-title" className="text-[clamp(1.5rem,1.4vw+1rem,2.125rem)] leading-[1.1] font-[650] tracking-[-0.02em]">
          Where your data goes
        </h2>
        <ul className="mt-8 grid grid-cols-[minmax(0,1fr)] border-t border-line md:grid-cols-3">
          {ITEMS.map((item, i) => (
            <li
              key={item.text}
              className={`flex flex-col gap-3 border-b border-line py-6 md:border-b-0 md:py-8 ${i > 0 ? "md:border-l md:pl-8" : ""} ${i < 2 ? "md:pr-8" : ""}`}
            >
              <span className="text-primary">{item.icon}</span>
              <p className="max-w-[28ch] text-[1.0625rem] leading-[1.45]">{item.text}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
