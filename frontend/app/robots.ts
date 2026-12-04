import type { MetadataRoute } from "next";

import { absoluteUrl } from "./_lib/site";

export default function robots(): MetadataRoute.Robots {
  const sitemap = absoluteUrl("/sitemap.xml");
  return {
    // /app is not disallowed on purpose: a crawler has to be able to fetch it to read its
    // noindex tag. Blocking it here would hide that tag. Only the private meeting pages are blocked.
    rules: { userAgent: "*", allow: ["/", "/app/sample"], disallow: ["/app/meetings/"] },
    // A sitemap needs a real address, so it is only listed when one is set.
    ...(sitemap ? { sitemap } : {}),
  };
}
