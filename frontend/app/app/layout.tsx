import type { Metadata } from "next";

import { AppShell } from "../_components/app/app-shell";
import "./app.css";

// The app is private: keep it out of search results.
export const metadata: Metadata = {
  title: "Meetings",
  robots: { index: false, follow: false },
};

export default function AppLayout({ children }: LayoutProps<"/app">) {
  return <AppShell>{children}</AppShell>;
}
