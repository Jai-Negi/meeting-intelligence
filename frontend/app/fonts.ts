import { Literata, Schibsted_Grotesk } from "next/font/google";

// Two voices. Literata is for words people said (transcripts, quoted lines).
// Schibsted Grotesk is for words the app wrote. Both are fetched at build time
// and served from this site, so the browser never calls Google.
export const said = Literata({
  subsets: ["latin"],
  display: "swap",
  preload: false,
  variable: "--font-said-face",
});

export const wrote = Schibsted_Grotesk({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-wrote-face",
});
