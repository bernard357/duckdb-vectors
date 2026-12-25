/** The names that look like a wrong one, as `difflib` of Python chooses them. */

/** Under this share of common characters, a name is not worth a suggestion. */
const CUTOFF = 0.5;

export function closest(
  wanted: string,
  names: Iterable<string>,
  limit = 5,
): string[] {
  const scored: [number, string][] = [];
  for (const name of new Set(names)) {
    const length = wanted.length + name.length;
    // At best, the shorter one is all in the longer one.
    if (2 * Math.min(wanted.length, name.length) < CUTOFF * length) continue;
    const score = (2 * common(name, wanted)) / length;
    if (score >= CUTOFF) scored.push([score, name]);
  }
  scored.sort((a, b) => b[0] - a[0] || (a[1] < b[1] ? 1 : -1));
  return scored.slice(0, limit).map(([, name]) => name);
}

/** Characters in the longest common run, and in those on each side of it. */
function common(a: string, b: string): number {
  let [size, endA, endB] = [0, 0, 0];
  let previous = new Array<number>(b.length + 1).fill(0);
  for (let i = 1; i <= a.length; i++) {
    const runs = new Array<number>(b.length + 1).fill(0);
    for (let j = 1; j <= b.length; j++) {
      if (a[i - 1] !== b[j - 1]) continue;
      runs[j] = previous[j - 1]! + 1;
      if (runs[j]! > size) [size, endA, endB] = [runs[j]!, i, j];
    }
    previous = runs;
  }
  if (size === 0) return 0;
  return (
    common(a.slice(0, endA - size), b.slice(0, endB - size)) +
    size +
    common(a.slice(endA), b.slice(endB))
  );
}
