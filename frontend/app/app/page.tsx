import type { Metadata } from "next";

import { LibraryList } from "../_components/library/library-list";
import { Dropzone } from "../_components/upload/dropzone";

export const metadata: Metadata = { title: "Meetings" };

export default function AppHome() {
  return (
    <div className="mx-auto max-w-[960px] px-4 pt-6 pb-16 sm:px-6 sm:pt-10">
      <h1 tabIndex={-1} className="mb-5 text-[2rem] leading-none font-[650] tracking-[-0.02em] outline-none">
        Meetings
      </h1>
      <Dropzone />
      <div className="mt-10">
        <LibraryList />
      </div>
    </div>
  );
}
