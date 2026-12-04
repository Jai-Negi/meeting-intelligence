import type { Metadata } from "next";

import { SITE_NAME, canonicalFor } from "../../_lib/site";
import { MeetingView } from "../../_components/meeting/meeting-view";

const TITLE = `Sample meeting | ${SITE_NAME}`;

export const metadata: Metadata = {
  title: { absolute: TITLE },
  description: "A hand-written sample meeting that shows how results, flags and the follow-up email look.",
  alternates: canonicalFor("/app/sample"),
  openGraph: {
    title: TITLE,
    description: "A hand-written sample meeting that shows how results, flags and the follow-up email look.",
    url: "/app/sample",
    type: "article",
    locale: "en_AU",
  },
  robots: { index: true, follow: true },
};

export default function SamplePage() {
  return <MeetingView id="sample" sample />;
}
