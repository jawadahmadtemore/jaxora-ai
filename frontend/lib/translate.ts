// Pure translation lookup with English fallback (unit-tested).
export type Dict = Record<string, string>;

export function translate(
  dicts: Record<string, Dict>, lang: string, key: string,
): string {
  return dicts[lang]?.[key] || dicts.en?.[key] || key;
}
