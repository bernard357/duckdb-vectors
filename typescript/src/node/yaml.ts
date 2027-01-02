/**
 * YAML as PyYAML reads and writes it.
 *
 * PyYAML follows YAML 1.1: `yes` is true, `010` is 8 and `2026-12-27` is a date.
 * The `yaml` package gives the structure and the place of each key, and the values
 * are read here. The writer is a port of the emitter of PyYAML, for the block
 * style with a width of 88: both languages then write the same files.
 */
import { type Document, isAlias, isMap, isScalar, isSeq, type Node, parseDocument } from "yaml";

import {
  dumps,
  Float,
  isMapping,
  length,
  type Mapping,
  Moment,
  strip,
  text as show,
  type Value,
} from "./python.ts";

/** A YAML text that cannot be read or changed. The message says why. */
export class LayoutError extends Error {}

const NULL = /^(?:~|null|Null|NULL|)$/;
const BOOLEAN =
  /^(?:yes|Yes|YES|no|No|NO|true|True|TRUE|false|False|FALSE|on|On|ON|off|Off|OFF)$/;
const TRUE = /^(?:yes|true|on)$/i;
const INTEGER =
  /^(?:[-+]?0b[01_]+|[-+]?0[0-7_]+|[-+]?(?:0|[1-9][0-9_]*)|[-+]?0x[0-9a-fA-F_]+|[-+]?[1-9][0-9_]*(?::[0-5]?[0-9])+)$/;
const FLOAT =
  /^(?:[-+]?[0-9][0-9_]*\.[0-9_]*(?:[eE][-+][0-9]+)?|\.[0-9][0-9_]*(?:[eE][-+][0-9]+)?|[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+\.[0-9_]*|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$/;
const TIMESTAMP =
  /^(?:\d{4}-\d\d-\d\d|\d{4}-\d\d?-\d\d?(?:[Tt]|[ \t]+)\d\d?:\d\d:\d\d(?:\.\d*)?(?:[ \t]*(?:Z|[-+]\d\d?(?::\d\d)?))?)$/;
const PARTS =
  /^(\d{4})-(\d\d?)-(\d\d?)(?:(?:[Tt]|[ \t]+)(\d\d?):(\d\d):(\d\d)(?:\.(\d*))?(?:[ \t]*(Z|([-+])(\d\d?)(?::(\d\d))?))?)?$/;
/** Without the line ends of YAML 1.1 that the `yaml` package reads as spaces. */
const READABLE =
  /^[\t\n\r\x20-\x7e\xa0-\u2027\u202a-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]*$/u;

/** Whether PyYAML reads a plain text as a text, and not as another value. */
function isText(plain: string): boolean {
  const others = [NULL, BOOLEAN, INTEGER, FLOAT, TIMESTAMP, /^(?:<<|=)$/];
  return !others.some((one) => one.test(plain));
}

function integer(source: string): number | bigint {
  const plain = source.replaceAll("_", "");
  const sign = plain.startsWith("-") ? -1n : 1n;
  const digits = plain.replace(/^[-+]/, "");
  let value: bigint;
  if (digits.includes(":")) {
    value = digits.split(":").reduce((sum, part) => sum * 60n + BigInt(part), 0n);
  } else if (/^0[0-7]+$/.test(digits)) value = BigInt(`0o${digits}`);
  else value = BigInt(digits);
  value *= sign;
  const short = Number(value);
  return Number.isSafeInteger(short) ? short : value;
}

function float(source: string): Float {
  const plain = source.replaceAll("_", "").toLowerCase();
  const sign = plain.startsWith("-") ? -1 : 1;
  const digits = plain.replace(/^[-+]/, "");
  if (digits === ".inf") return new Float(sign * Infinity);
  if (digits === ".nan") return new Float(NaN);
  const value = digits.split(":").reduce((sum, part) => sum * 60 + Number(part), 0);
  return new Float(sign * value);
}

function timestamp(source: string): Moment {
  const [, year, month, day, hour, minute, second, fraction, zone, sign, hours, minutes] =
    PARTS.exec(source)!;
  const two = (part: string | undefined) => (part ?? "0").padStart(2, "0");
  const date = `${year}-${two(month)}-${two(day)}`;
  const known = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(known.valueOf()) || known.toISOString().slice(0, 10) !== date) {
    throw new LayoutError(`${date} is not a date`);
  }
  if (hour === undefined) return new Moment(date);
  if (Number(hour) > 23 || Number(minute) > 59 || Number(second) > 59) {
    throw new LayoutError(`${source} is not a time`);
  }
  const micros = (fraction ?? "").slice(0, 6).padEnd(6, "0");
  const time = `${two(hour)}:${minute}:${second}${Number(micros) ? `.${micros}` : ""}`;
  if (!zone) return new Moment(date, time);
  const zero = zone === "Z" || Number(hours) + Number(minutes ?? 0) === 0;
  return new Moment(date, time, zero ? "+00:00" : `${sign}${two(hours)}:${two(minutes)}`);
}

/** The mappings with a key that is not a text: they cannot be written again. */
const unusual = new WeakSet<Mapping>();

/** Whether a mapping can be written with the keys that it was read with. */
export function isWritten(value: Mapping): boolean {
  return !unusual.has(value);
}

function construct(node: unknown, document: Document): Value {
  if (isAlias(node)) return construct(node.resolve(document), document);
  const tag = (node as Node | null)?.tag;
  if (isMap(node)) {
    const found: Mapping = new Map();
    const merged: Mapping[] = [];
    for (const { key, value } of node.items) {
      if (isScalar(key) && key.type === "PLAIN" && key.value === "<<") {
        const source = construct(value, document);
        merged.push(...((Array.isArray(source) ? source : [source]) as Mapping[]));
        unusual.add(found);
        continue;
      }
      const name = construct(key, document);
      if (Array.isArray(name) || isMapping(name)) throw new LayoutError("a key is a list");
      if (typeof name !== "string") unusual.add(found);
      found.set(name instanceof Moment ? name.text() : show(name), construct(value, document));
    }
    for (const source of merged) {
      if (!isMapping(source)) throw new LayoutError("only a mapping can be merged");
      for (const [key, value] of source) if (!found.has(key)) found.set(key, value);
    }
    return found;
  }
  if (isSeq(node)) return node.items.map((item) => construct(item, document));
  if (!isScalar(node)) return null;
  const source = node.value === null ? "" : String(node.value);
  const named = /^tag:yaml\.org,2002:(int|float|bool|null|timestamp)$/.exec(tag ?? "")?.[1];
  if (named !== undefined) return tagged(named, source);
  if (tag && tag !== "!" && !tag.endsWith(":str")) {
    throw new LayoutError(`the tag ${tag} is not read`);
  }
  if (tag || (node.type !== "PLAIN" && node.type !== undefined)) return source;
  if (NULL.test(source)) return null;
  if (BOOLEAN.test(source)) return TRUE.test(source);
  if (INTEGER.test(source)) return integer(source);
  if (FLOAT.test(source)) return float(source);
  if (TIMESTAMP.test(source)) return timestamp(source);
  if (source === "=") throw new LayoutError("the value = is not read");
  return source;
}

/** A value whose type is written, such as `!!int "12"`. */
function tagged(name: string, source: string): Value {
  if (name === "null") return null;
  if (name === "bool" && BOOLEAN.test(source)) return TRUE.test(source);
  if (name === "int" && INTEGER.test(source)) return integer(source);
  if (name === "float" && FLOAT.test(source)) return float(source);
  if (name === "float" && INTEGER.test(source)) return new Float(Number(integer(source)));
  if (name === "timestamp" && TIMESTAMP.test(source)) return timestamp(source);
  throw new LayoutError(`${source} is not a ${name}`);
}

function parse(yaml: string): Document {
  if (!READABLE.test(yaml)) throw new LayoutError("a character is not allowed");
  const document = parseDocument(yaml, {
    version: "1.1",
    schema: "failsafe",
    uniqueKeys: false,
    logLevel: "silent",
  });
  if (document.errors[0]) throw new LayoutError(document.errors[0].message);
  return document;
}

/** The value of a YAML text, as `yaml.safe_load`. */
export function load(yaml: string): Value {
  const document = parse(yaml);
  return construct(document.contents, document);
}

/** The content of a file that must be a mapping, empty for an empty text. */
export function loadMapping(yaml: string): Mapping {
  let document: Document;
  try {
    document = parse(yaml);
  } catch {
    throw new LayoutError("the file does not parse");
  }
  const root = document.contents;
  if (root === null || (isScalar(root) && !root.value)) return new Map();
  if (!isMap(root)) throw new LayoutError("the file is not a mapping");
  try {
    return construct(root, document) as Mapping;
  } catch {
    throw new LayoutError("the file has a value that cannot be read");
  }
}

// Changing one key

const LINES = /[^\n\r\v\f\x1c-\x1e\x85\u2028\u2029]*(?:\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029])|.+$/gs;

/** Where the content of a block ends, before the comments that follow it. */
function contentEnd(yaml: string, start: number, end: number): number {
  const lines: string[] = yaml.slice(start, end).match(LINES) ?? [];
  while (lines.length > 0 && (!strip(lines.at(-1)!) || lines.at(-1)!.startsWith("#"))) {
    lines.pop();
  }
  return start + lines.join("").length;
}

/**
 * The text with one of its top keys set to a value. The rest stays as it is. The
 * result is read again, and a text that cannot be changed safely is refused.
 */
export function setBlock(yaml: string, name: string, value: Mapping): string {
  const expected = loadMapping(yaml);
  if (unusual.has(value)) {
    throw new LayoutError("the layout of the file does not allow a safe change");
  }
  const ends = (added: string) =>
    yaml.includes("\r\n") ? added.replaceAll("\n", "\r\n") : added;
  const block = ends(dump(new Map([[name, value]])));
  const root = parse(yaml).contents;
  const starts = isMap(root)
    ? root.items.map(({ key }) => [show(construct(key, parse(""))), (key as Node).range![0]] as const)
    : [];
  const start = starts.find(([key]) => key === name)?.[1];
  let edited: string;
  if (start === undefined) {
    edited = yaml + (yaml === "" || yaml.endsWith("\n") ? "" : ends("\n")) + block;
  } else {
    const later = starts.map(([, at]) => at).filter((at) => at > start);
    const end = Math.min(yaml.length, ...later);
    edited = yaml.slice(0, start) + block + yaml.slice(contentEnd(yaml, start, end));
  }
  expected.set(name, value);
  let same = false;
  try {
    same = canonical(loadMapping(edited)) === canonical(expected);
  } catch {
    // It does not parse any more.
  }
  if (!same) throw new LayoutError("the layout of the file does not allow a safe change");
  return edited;
}

/** A text that is the same for equal values, where a date is not its text. */
function canonical(value: Value): string {
  const marked = (one: Value): Value => {
    if (one instanceof Moment) return ["moment", one.text()];
    if (Array.isArray(one)) return one.map(marked);
    if (isMapping(one)) return new Map([...one].map(([key, item]) => [key, marked(item)]));
    return one;
  };
  return dumps(marked(value), { sorted: true });
}

// Writing

const WIDTH = 88;
const BREAKS = "\n\x85\u2028\u2029";
const BLANKS = "\0 \t\r\n\x85\u2028\u2029";
const ESCAPES: Record<string, string> = {
  "\0": "0",
  "\x07": "a",
  "\b": "b",
  "\t": "t",
  "\n": "n",
  "\v": "v",
  "\f": "f",
  "\r": "r",
  "\x1b": "e",
  '"': '"',
  "\\": "\\",
  "\x85": "N",
  "\xa0": "_",
  "\u2028": "L",
  "\u2029": "P",
};

/** The styles that a text allows, as `analyze_scalar` decides. */
function styles(chars: string[]): { plain: boolean; single: boolean; block: boolean; multiline: boolean } {
  const first = chars[0];
  if (first === undefined) return { plain: true, single: true, block: false, multiline: false };
  const isBreak = (char: string | undefined) => char !== undefined && BREAKS.includes(char);
  const isBlank = (char: string | undefined) => char === undefined || BLANKS.includes(char);
  const start = chars.slice(0, 3).join("");
  let indicator = start === "---" || start === "...";
  let [multiline, special, breakSpace, spaceBreak] = [false, false, false, false];
  chars.forEach((char, at) => {
    const followed = isBlank(chars[at + 1]);
    if (at === 0) {
      if ("#,[]{}&*!|>'\"%@`".includes(char)) indicator = true;
      if ("?:-".includes(char) && followed) indicator = true;
    } else if ((char === ":" && followed) || (char === "#" && isBlank(chars[at - 1]))) {
      indicator = true;
    }
    if (isBreak(char)) multiline = true;
    if (!/^[\n\x20-\x7e\x85\xa0-\ud7ff\ue000-\ufefe\uff00-\ufffd\u{10000}-\u{10fffe}]$/u.test(char)) {
      special = true;
    }
    if (char === " " && isBreak(chars[at - 1])) breakSpace = true;
    if (isBreak(char) && chars[at - 1] === " ") spaceBreak = true;
  });
  const last = chars.at(-1)!;
  const edge = [first, last].some((char) => char === " " || isBreak(char));
  const unsafe = spaceBreak || special;
  return {
    plain: !(edge || breakSpace || unsafe || multiline || indicator),
    single: !(breakSpace || unsafe),
    block: !(last === " " || unsafe),
    multiline,
  };
}

class Emitter {
  output = "";
  /** Whether the last text ends with blank lines, which need an end mark. */
  open = false;
  #column = 0;
  #whitespace = true;
  #indention = true;

  #write(data: string): void {
    this.output += data;
    this.#column += length(data);
  }

  #break(data = "\n"): void {
    this.output += data;
    this.#whitespace = this.#indention = true;
    this.#column = 0;
  }

  indent(indent: number): void {
    const beyond = this.#column > indent || (this.#column === indent && !this.#whitespace);
    if (!this.#indention || beyond) this.#break();
    if (this.#column < indent) {
      this.#whitespace = true;
      this.#write(" ".repeat(indent - this.#column));
    }
  }

  indicator(data: string, spaced: boolean, indention = false): void {
    this.#write(this.#whitespace || !spaced ? data : ` ${data}`);
    this.#whitespace = false;
    this.#indention &&= indention;
    this.open = false;
  }

  value(value: Value, indent: number, inMapping: boolean): void {
    if (Array.isArray(value)) {
      if (value.length === 0) return this.indicator("[]", true);
      const inner = inMapping && !this.#indention ? indent : indent + 2;
      for (const item of value) {
        this.indent(inner);
        this.indicator("-", true, true);
        this.value(item, inner, false);
      }
    } else if (isMapping(value)) {
      if (value.size === 0) return this.indicator("{}", true);
      if (unusual.has(value)) throw new LayoutError("a key is not a text");
      this.entries(value, indent + 2);
    } else this.scalar(value, indent + 2, false);
  }

  entries(value: Mapping, indent: number): void {
    for (const [key, item] of value) {
      this.indent(indent);
      if (key === "" || key.includes("\n") || length(key) >= 128) {
        throw new LayoutError("a key cannot be written");
      }
      this.scalar(key, indent + 2, true);
      this.indicator(":", false);
      this.value(item, indent, true);
    }
  }

  scalar(value: Exclude<Value, Value[] | Mapping>, indent: number, key: boolean): void {
    if (typeof value !== "string") return this.#plain([...literal(value)], indent, false);
    const chars = [...value];
    const allowed = styles(chars);
    const literalBlock = value.includes("\n");
    if (!literalBlock && allowed.plain && isText(value)) this.#plain(chars, indent, !key);
    else if (literalBlock && !key && allowed.block) this.#literal(chars, indent);
    else if (!literalBlock && allowed.single && !(key && allowed.multiline)) {
      this.#single(chars, indent, !key);
    } else this.#double(chars, indent, !key);
  }

  #plain(chars: string[], indent: number, split: boolean): void {
    if (!this.#whitespace) this.#write(" ");
    this.#whitespace = this.#indention = false;
    this.#folded(chars, indent, split, false);
  }

  #single(chars: string[], indent: number, split: boolean): void {
    this.indicator("'", true);
    this.#folded(chars, indent, split, true);
    this.indicator("'", false);
  }

  /** Words and spaces, where one space after the width becomes a new line. */
  #folded(chars: string[], indent: number, split: boolean, quoted: boolean): void {
    let at = 0;
    while (at < chars.length) {
      const start = at;
      const kind = chars[at] === " " ? "space" : BREAKS.includes(chars[at]!) ? "break" : "word";
      const same = (char: string) =>
        kind === "space" ? char === " " : BREAKS.includes(char) === (kind === "break") && char !== " ";
      while (at < chars.length && same(chars[at]!)) at++;
      const run = chars.slice(start, at);
      if (kind === "space") {
        const inside = !quoted || (start !== 0 && at !== chars.length);
        if (run.length === 1 && this.#column > WIDTH && split && inside) {
          this.indent(indent);
          this.#whitespace = this.#indention = false;
        } else this.#write(run.join(""));
      } else if (kind === "break") {
        if (run[0] === "\n") this.#break();
        for (const one of run) this.#break(one);
        this.indent(indent);
      } else this.#write(quoted ? run.join("").replaceAll("'", "''") : run.join(""));
    }
    this.#whitespace = this.#indention = false;
  }

  #double(chars: string[], indent: number, split: boolean): void {
    this.indicator('"', true);
    let start = 0;
    for (let end = 0; end <= chars.length; end++) {
      const char = chars[end];
      if (char === undefined || !/^[\x20\x21\x23-\x5b\x5d-\x7e\xa0-\u2027\u202a-\ud7ff\ue000-\ufefe\uff00-\ufffd]$/.test(char)) {
        if (start < end) this.#write(chars.slice(start, end).join(""));
        start = end;
        if (char !== undefined) {
          const code = char.codePointAt(0)!.toString(16).toUpperCase();
          const [mark, size] = code.length <= 2 ? ["x", 2] : code.length <= 4 ? ["u", 4] : ["U", 8];
          this.#write(`\\${ESCAPES[char] ?? mark + code.padStart(size as number, "0")}`);
          start = end + 1;
        }
      }
      const inside = 0 < end && end < chars.length - 1 && (char === " " || start >= end);
      if (inside && this.#column + (end - start) > WIDTH && split) {
        this.#write(`${chars.slice(start, end).join("")}\\`);
        if (start < end) start = end;
        this.indent(indent);
        this.#whitespace = this.#indention = false;
        if (chars[start] === " ") this.#write("\\");
      }
    }
    this.indicator('"', false);
  }

  #literal(chars: string[], indent: number): void {
    const last = chars.at(-1)!;
    let hints = ` ${BREAKS}`.includes(chars[0]!) ? "2" : "";
    if (!BREAKS.includes(last)) hints += "-";
    else if (chars.length === 1 || BREAKS.includes(chars.at(-2)!)) hints += "+";
    this.indicator(`|${hints}`, true);
    this.open = hints.endsWith("+");
    this.#break();
    let fresh = true;
    for (const char of chars) {
      if (BREAKS.includes(char)) {
        this.#break(char);
        fresh = true;
        continue;
      }
      if (fresh) this.indent(indent);
      fresh = false;
      this.#write(char);
      this.#whitespace = this.#indention = false;
    }
  }
}

function literal(value: null | boolean | number | bigint | Float | Moment): string {
  if (value === null) return "null";
  if (!(value instanceof Float)) return String(value);
  const shown = String(value);
  if (/^-?(?:inf|nan)$/.test(shown)) return shown.replace(/(inf|nan)/, ".$1");
  return shown.includes(".") ? shown : shown.replace("e", ".0e");
}

/** A mapping in YAML, as `dump_yaml` of the Python package writes it. */
export function dump(value: Mapping): string {
  const emitter = new Emitter();
  if (value.size === 0) return "{}\n";
  emitter.entries(value, 0);
  emitter.indent(0);
  if (emitter.open) {
    emitter.indicator("...", true);
    emitter.indent(0);
  }
  return emitter.output;
}
