/** The locators of the documents: `file://faq/billing.md`, `memory://notes`. */

const SCHEMES = new Set(["file", "memory"]);
const SEPARATOR = "://";

/** The canonical locator and its path, or nothing when the grammar refuses it. */
export function parse(value: string): { locator: string; path: string } | undefined {
  const text = value.trim();
  const at = text.indexOf(SEPARATOR);
  if (at < 0) return undefined;
  const scheme = text.slice(0, at).replace(/:+$/, "");
  const path = text.slice(at + SEPARATOR.length);
  const steps = path.split("/");
  if (!SCHEMES.has(scheme) || steps.some((step) => ["", ".", ".."].includes(step))) {
    return undefined;
  }
  return { locator: `${scheme}${SEPARATOR}${path}`, path };
}

/** The path of a locator, or the value itself when it is not a locator. */
export function localPath(value: string): string {
  return parse(value)?.path ?? value;
}

/** The value as a locator: a bare path is a file, and a wrong one is unchanged. */
export function asLocator(value: string): string {
  if (value === "") return "";
  return (parse(value) ?? parse(`file://${value}`))?.locator ?? value;
}
