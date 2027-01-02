/** What a reading takes of a document: whole lines, up to a limit. */
import type { DocumentText, ReadOptions } from "./types.ts";

const MAX_BYTES = 64 * 1024;
const HARD_MAX_BYTES = 1024 * 1024;

/** The lines of a text, with the line ends of Python's `str.splitlines`. */
export function splitLines(text: string): string[] {
  const lines = text.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/);
  if (lines.at(-1) === "") lines.pop();
  return lines;
}

export function takeLines(
  lines: readonly string[],
  { maxLines, maxBytes = MAX_BYTES }: Pick<ReadOptions, "maxLines" | "maxBytes">,
  hardMaxBytes = HARD_MAX_BYTES,
): { taken: string[]; reason: DocumentText["truncationReason"] } {
  const limit = Math.min(maxBytes, hardMaxBytes);
  const encoder = new TextEncoder();
  const taken: string[] = [];
  let used = 0;
  for (const line of lines) {
    if (maxLines !== undefined && taken.length >= maxLines) {
      return { taken, reason: "max_lines" };
    }
    const bytes = encoder.encode(line);
    if (used + bytes.length + 1 > limit) {
      // Cut a first line that is too long, or nobody could read past it.
      if (taken.length === 0) taken.push(clip(bytes, limit));
      return { taken, reason: "max_bytes" };
    }
    taken.push(line);
    used += bytes.length + 1;
  }
  return { taken, reason: "" };
}

/** At most `limit` bytes, never a part of a character. */
function clip(bytes: Uint8Array, limit: number): string {
  // A stream keeps an unfinished character for later: here, it is dropped.
  const decoder = new TextDecoder("utf-8", { ignoreBOM: true });
  return decoder.decode(bytes.subarray(0, limit), { stream: true });
}
