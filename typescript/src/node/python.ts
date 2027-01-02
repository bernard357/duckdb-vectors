/**
 * The values and the texts of Python, where JavaScript would answer differently.
 *
 * A version and a fingerprint are hashes of what Python writes: one character of
 * difference, and the next indexing would write every note again.
 */

/** A number that Python writes with a point: 1.0 is not 1. */
export class Float {
  readonly value: number;

  constructor(value: number) {
    this.value = value;
  }

  /** As `repr` writes it. */
  toString(): string {
    const { value } = this;
    if (Number.isNaN(value)) return "nan";
    if (!Number.isFinite(value)) return value > 0 ? "inf" : "-inf";
    if (value === 0) return Object.is(value, -0) ? "-0.0" : "0.0";
    const [digits, power] = value.toExponential().split("e") as [string, string];
    const exponent = Number(power);
    if (exponent < -4 || exponent >= 16) {
      const size = String(Math.abs(exponent)).padStart(2, "0");
      return `${digits}e${exponent < 0 ? "-" : "+"}${size}`;
    }
    if (exponent >= 0) return Number.isInteger(value) ? `${value}.0` : String(value);
    return value.toFixed(Math.max(1, digits.replace(/[-.]/g, "").length - 1 - exponent));
  }
}

/** A date or a time of a YAML file, which JSON stores in ISO 8601. */
export class Moment {
  readonly date: string;
  /** `14:12:00`, with six decimals when it has a fraction. */
  readonly time: string | undefined;
  /** `+00:00`, or nothing when the time has no zone. */
  readonly offset: string;

  constructor(date: string, time?: string, offset = "") {
    this.date = date;
    this.time = time;
    this.offset = offset;
  }

  text(separator = "T"): string {
    if (this.time === undefined) return this.date;
    return `${this.date}${separator}${this.time}${this.offset}`;
  }

  toString(): string {
    return this.text(" ");
  }
}

export type Mapping = Map<string, Value>;
/** What YAML and JSON hold. A mapping keeps its order, which an object would lose. */
export type Value =
  | null
  | boolean
  | number
  | bigint
  | string
  | Float
  | Moment
  | Value[]
  | Mapping;

export function isMapping(value: unknown): value is Mapping {
  return value instanceof Map;
}

/** A mapping from an object of this package, whose names are never numbers. */
export function mapping(values: Record<string, Value | undefined>): Mapping {
  const kept = Object.entries(values).filter(([, value]) => value !== undefined);
  return new Map(kept as [string, Value][]);
}

// Texts

const SPACE = "\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const AROUND = new RegExp(`^[${SPACE}]+|[${SPACE}]+$`, "g");
const BETWEEN = new RegExp(`[${SPACE}]+`);
/** To build other expressions with the spaces of Python. */
export const SPACES = SPACE;

export function strip(text: string): string {
  return text.replace(AROUND, "");
}

/** The words between spaces, as `str.split` without an argument. */
export function words(text: string): string[] {
  return strip(text)
    .split(BETWEEN)
    .filter((word) => word !== "");
}

/** The length in characters, where JavaScript counts an emoji twice. */
export function length(text: string): number {
  let count = 0;
  for (const _ of text) count++;
  return count;
}

export function casefold(text: string): string {
  return text.toLowerCase().replaceAll("ß", "ss").replaceAll("ς", "σ");
}

/** A text between quotes, as Python shows it in a message. */
export function repr(text: string): string {
  const quote = text.includes("'") && !text.includes('"') ? '"' : "'";
  const body = text
    .replaceAll("\\", "\\\\")
    .replaceAll("\n", "\\n")
    .replaceAll("\r", "\\r")
    .replaceAll("\t", "\\t");
  return quote + (quote === "'" ? body.replaceAll("'", "\\'") : body) + quote;
}

/** A scalar as `str` gives it. */
export function text(value: Value): string {
  if (value === null) return "None";
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "object" && !(value instanceof Float || value instanceof Moment)) {
    return dumps(value);
  }
  return String(value);
}

/** The order of Python, by character: JavaScript compares halves of an emoji. */
export function compare(a: string, b: string): number {
  const [one, other] = [a[Symbol.iterator](), b[Symbol.iterator]()];
  for (;;) {
    const [x, y] = [one.next(), other.next()];
    if (x.done || y.done) return Number(!x.done) - Number(!y.done);
    if (x.value !== y.value) return x.value.codePointAt(0)! - y.value.codePointAt(0)!;
  }
}

// JSON

interface Form {
  sorted?: boolean;
  /** `ensure_ascii`, which is on by default in Python. */
  ascii?: boolean;
  /** Without spaces, as Pydantic writes. */
  compact?: boolean;
}

/** As `json.dumps`. */
export function dumps(value: Value, form: Form = {}): string {
  const { sorted = false, ascii = true, compact = false } = form;
  const [comma, colon] = compact ? [",", ":"] : [", ", ": "];
  const quoted = (one: string) => {
    const json = JSON.stringify(one);
    if (!ascii) return json;
    return json.replace(
      /[\x7f-\uffff]/g,
      (char) => `\\u${char.charCodeAt(0).toString(16).padStart(4, "0")}`,
    );
  };
  const write = (one: Value): string => {
    if (one === null) return "null";
    if (typeof one === "string") return quoted(one);
    if (one instanceof Moment) return quoted(one.text());
    if (one instanceof Float) {
      const shown = String(one);
      return { nan: "NaN", inf: "Infinity", "-inf": "-Infinity" }[shown] ?? shown;
    }
    if (Array.isArray(one)) return `[${one.map(write).join(comma)}]`;
    if (isMapping(one)) {
      const entries = [...one];
      if (sorted) entries.sort(([a], [b]) => compare(a, b));
      const pairs = entries.map(([key, item]) => quoted(key) + colon + write(item));
      return `{${pairs.join(comma)}}`;
    }
    return String(one);
  };
  return write(value);
}

/** As `json.loads`: 1.0 stays a float, and a large whole number stays exact. */
export function loads(json: string): Value {
  const revive = (_key: string, value: unknown, context?: { source?: string }): unknown => {
    if (typeof value === "number") {
      const source = context?.source ?? String(value);
      if (!/^-?\d+$/.test(source)) return new Float(value);
      return Number.isSafeInteger(value) ? value : BigInt(source);
    }
    if (typeof value !== "object" || value === null || Array.isArray(value)) return value;
    if (value instanceof Float) return value;
    return new Map(Object.entries(value));
  };
  return JSON.parse(json, revive as (key: string, value: unknown) => unknown) as Value;
}

/** What Python reads back from JSON: a date is a text. */
export function jsonNative(value: Value): Value {
  if (value instanceof Moment) return value.text();
  if (Array.isArray(value)) return value.map(jsonNative);
  if (isMapping(value)) {
    return new Map([...value].map(([key, item]) => [key, jsonNative(item)]));
  }
  return value;
}

/** Plain objects, for the answers that a program reads. */
export function plainValue(value: Value): unknown {
  if (value instanceof Float) return value.value;
  if (value instanceof Moment) return value.text();
  if (Array.isArray(value)) return value.map(plainValue);
  if (isMapping(value)) {
    return Object.fromEntries([...value].map(([key, item]) => [key, plainValue(item)]));
  }
  return value;
}
