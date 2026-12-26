/** The moments when a page stops, and those that the SDK must not cause (SC-006). */

/** A moment when the page did not answer, and the last call made before it ended. */
export interface Pause {
  /** By a timer of the page, which a browser may delay, or by messages of a worker. */
  seenBy: "timer" | "messages";
  during: string;
  /** Milliseconds from the start of this call to the end of the pause. */
  after: number;
  milliseconds: number;
}

const LONGEST = 50;

/**
 * Gives the pauses that are too long. WebKit on Linux stops a page that only downloads
 * the engine, without the SDK. An opening may stop up to twice as long as these
 * downloads, since the pause changes from one run to the next. Nothing else may.
 */
export function tooLong(pauses: Pause[], withoutSdk: Pause[]): Pause[] {
  const downloads = withoutSdk
    .filter(({ during }) => during.startsWith("control: download"))
    .map(({ milliseconds }) => milliseconds);
  const browser = Math.max(0, ...downloads);
  const opening = browser > LONGEST ? 2 * browser : LONGEST;
  return pauses.filter(
    ({ during, milliseconds }) => milliseconds > (during === "open" ? opening : LONGEST),
  );
}
