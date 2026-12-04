/** The public address, only when the operator sets one. Null means no canonical, no sitemap. */
export const SITE_URL: string | null = process.env.NEXT_PUBLIC_SITE_URL?.replace(/\/+$/, "") || null;

/** A full address for a path, or null with no site URL. */
export function absoluteUrl(path: string): string | null {
  return SITE_URL ? `${SITE_URL}${path}` : null;
}

/** Metadata `alternates` for a page: a canonical only when the address is known. */
export function canonicalFor(path: string): { canonical: string } | undefined {
  return SITE_URL ? { canonical: path } : undefined;
}

export const SITE_NAME = "Meeting Intelligence";
