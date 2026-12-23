// After Huo comes back, its page takes the place of the shell's own "Huo does not answer" one. That one
// must not stay in the history: "back" would land on it, and it would send him forward again.

/** Which entries to take out, the last first, so that the numbers of the others stay true. */
export function stale(entries, active, own) {
  const now = entries[active]?.url;
  if (!now || now.startsWith(own)) return [];
  const out = [];
  entries.forEach((entry, index) => {
    if (index === active) return;
    const next = entries.slice(index + 1).find((one) => !one.url.startsWith(own));
    // The page that failed is there twice: before the shell's page and after it.
    const failed = entries[index + 1]?.url.startsWith(own) && next?.url === entry.url;
    if (entry.url.startsWith(own) || failed) out.push(index);
  });
  return out.reverse();
}
