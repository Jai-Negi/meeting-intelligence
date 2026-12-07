import type { Metadata, Viewport } from "next";

import { SITE_NAME, SITE_URL } from "./_lib/site";
import { said, wrote } from "./fonts";
import "./globals.css";

export const metadata: Metadata = {
  ...(SITE_URL ? { metadataBase: new URL(SITE_URL) } : {}),
  title: { default: `${SITE_NAME}: meeting recordings to action items`, template: `%s | ${SITE_NAME}` },
  description:
    "Upload a meeting recording and get a transcript, action items, decisions, a summary and a follow-up email, with anything the meeting never said marked.",
  applicationName: SITE_NAME,
};

export const viewport: Viewport = {
  themeColor: "#F5F4F0",
  colorScheme: "light",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en-AU" className={`${said.variable} ${wrote.variable}`}>
      <body className="min-h-dvh bg-ground font-wrote text-ink antialiased">
        <a href="#main" className="skip-link">
          Skip to the main content
        </a>
        {children}
      </body>
    </html>
  );
}
