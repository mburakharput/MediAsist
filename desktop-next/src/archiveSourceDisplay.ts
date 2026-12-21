/** Returns only the clean source filename (without any temporary/staging or parent folders). */
export function displayArchiveSource(source: string) {
  const normalized = source.replace(/\\/g, "/");
  const base = normalized.split("/").filter(Boolean).pop();
  return base || source;
}
