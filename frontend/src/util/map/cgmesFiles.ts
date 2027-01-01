/** Files of a CGMES delivery: XML profiles, or archives with them. */
export const isCgmesFile = (name: string) => /\.(xml|zip)$/i.test(name);

/**
 * The name of the map: that of the one file, or what the names of several profiles have in common
 * (`2027_Netz_EQ.xml`, `2027_Netz_TP.xml` → `2027_Netz`).
 */
export function cgmesName(files: readonly string[]): string {
  const stems = files.map((name) => name.replace(/\.(xml|zip)$/i, ''));
  let common = stems[0] ?? '';
  for (const stem of stems) while (!stem.startsWith(common)) common = common.slice(0, -1);
  if (stems.length > 1) common = common.replace(/[^\p{L}\p{N}]+$/u, '');
  return common.length >= 3 ? common : 'CGMES-Netz';
}
