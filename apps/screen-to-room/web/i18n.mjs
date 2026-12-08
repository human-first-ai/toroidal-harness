// SPDX-License-Identifier: MIT
// Contributor: Grok (Grokbot). Beta 0.3 translation scaffold. Strings live in web/i18n/<lang>.json
// (shared with the Python CLI). English is the source and the fallback for any missing key.
export const SUPPORTED = ["en", "es"];

// A saved choice wins; otherwise the first browser language we support; otherwise English.
export function pickLanguage(saved, languages = []) {
  if (SUPPORTED.includes(saved)) return saved;
  for (const l of languages) {
    const primary = String(l).toLowerCase().split("-")[0];
    if (SUPPORTED.includes(primary)) return primary;
  }
  return "en";
}

// One pass over the template, so values containing "{...}" are never expanded again.
export function fmt(template, vars = {}) {
  return String(template).replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m));
}

export function merge(en, other) {
  return { ...en, ...(other || {}), _meta: (other || en)._meta };
}

export async function loadStrings(lang, fetcher = fetch) {
  const get = async (l) => (await fetcher(`i18n/${l}.json`)).json();
  const en = await get("en");
  return lang === "en" ? en : merge(en, await get(lang));
}
