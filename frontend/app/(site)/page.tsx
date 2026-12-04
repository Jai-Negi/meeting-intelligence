import type { Metadata } from "next";

import { canonicalFor, SITE_NAME, SITE_URL } from "../_lib/site";
import { Close } from "./close";
import { Data } from "./data";
import { Hero } from "./hero";
import { How } from "./how";
import { Outputs } from "./outputs";
import { Proof } from "./proof";
import { Trust } from "./trust";
import "./landing.css";

const TITLE = `${SITE_NAME}: meeting recordings to action items`;
const DESCRIPTION =
  "Upload a meeting recording and get a transcript, action items, decisions, a summary and a follow-up email. Anything the meeting never said is clearly marked.";

export const metadata: Metadata = {
  title: { absolute: TITLE },
  description: DESCRIPTION,
  // Without a site address there is nothing real to point at, so no canonical.
  alternates: canonicalFor("/"),
  openGraph: {
    title: TITLE,
    description: DESCRIPTION,
    url: "/",
    siteName: "Meeting Intelligence",
    type: "website",
    locale: "en_AU",
  },
  twitter: {
    card: "summary_large_image",
    title: TITLE,
    description: DESCRIPTION,
  },
};

const JSON_LD = {
  "@context": "https://schema.org",
  "@type": "SoftwareApplication",
  name: SITE_NAME,
  ...(SITE_URL ? { url: SITE_URL } : {}),
  applicationCategory: "BusinessApplication",
  operatingSystem: "Web",
  description: DESCRIPTION,
};

export default function LandingPage() {
  return (
    <div className="landing">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(JSON_LD).replace(/</g, "\\u003c") }}
      />
      <Hero />
      <Trust />
      <Outputs />
      <How />
      <Proof />
      <Data />
      <Close />
    </div>
  );
}
