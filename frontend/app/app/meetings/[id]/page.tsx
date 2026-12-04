import type { Metadata } from "next";

import { MeetingView } from "../../../_components/meeting/meeting-view";

export const metadata: Metadata = {
  title: "Meeting",
  robots: { index: false, follow: false },
};

export default async function MeetingPage({ params }: PageProps<"/app/meetings/[id]">) {
  const { id } = await params;
  return <MeetingView id={id} />;
}
