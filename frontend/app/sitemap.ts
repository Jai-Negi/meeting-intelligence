import type { MetadataRoute } from "next";

import { absoluteUrl } from "./_lib/site";

export default function sitemap(): MetadataRoute.Sitemap {
  const home = absoluteUrl("/");
  const sample = absoluteUrl("/app/sample");
  return home && sample ? [{ url: home }, { url: sample }] : [];
}
