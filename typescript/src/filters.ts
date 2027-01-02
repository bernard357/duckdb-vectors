/**
 * The filters of the MCP tools, as a condition on `chunk_id`.
 *
 * It follows `duckdb_vectors.filters`, with the built-in fields on and an unknown
 * attribute refused. Every value is a parameter with its type, never a part of the
 * text of the query.
 */
import { closest } from "./closest.ts";
import { KnowledgeBaseError } from "./errors.ts";
import { asLocator } from "./locator.ts";
import type { Filter, Scalar } from "./types.ts";

/** A part of a query, with a parameter for each `?`. */
export interface Clause {
  text: string;
  params: Scalar[];
}

/** What the filters of a file can name. */
export interface Vocabulary {
  /** As they are stored: `$.audience`, or `$.topics[*]` for a list. */
  paths: ReadonlySet<string>;
  /** The address of each concept by its short name, when there is a scheme. */
  concepts?: ReadonlyMap<string, string> | undefined;
}

type Kind = "text" | "number" | "time";

/** The built-in fields: the column of `chunks`, and the kind of its values. */
export const FIELDS: ReadonlyMap<string, { column: string; kind: Kind }> = new Map([
  ["text", { column: "text", kind: "text" }],
  ["locator", { column: "locator", kind: "text" }],
  ["title", { column: "title", kind: "text" }],
  ["position", { column: "position", kind: "number" }],
  ["indexed_at", { column: "stamped_at", kind: "time" }],
]);
/** A field of the MCP tools, about drafts that the SDK does not read. */
const GROUP = "cluster_group";
const SUBJECT = "skos.subject";

const EQUALITY = ["eq", "ne", "in", "nin"];
const ORDER = new Map([
  ["gt", ">"],
  ["gte", ">="],
  ["lt", "<"],
  ["lte", "<="],
]);
/** An expression comes last: the strings beside it leave it fewer texts to read. */
const TEXT = new Map([
  ["prefix", "starts_with"],
  ["contains", "contains"],
  ["matches", "regexp_matches"],
]);
const INSENSITIVE = "caseInsensitive";
const OPERATORS = [
  ...EQUALITY,
  ...ORDER.keys(),
  ...TEXT.keys(),
  ...["all", "exists", "type", "under", INSENSITIVE],
];
/** Letters, digits and `_` as Python has them in `\w`. */
const PATH = /^(?:\$\.)?[\p{L}\p{Nl}\p{No}_](?:[\p{L}\p{N}_ .-]|\[\*\])*$/u;
const MAX_NAMES = 20;

/** Whether a filter can name a path of the file. */
export function isName(path: string): boolean {
  return PATH.test(path);
}

/** The name of a built-in field that hides an attribute of the file. */
export function hidden(name: string): boolean {
  return FIELDS.has(name) || name === GROUP;
}

export function compileFilter(filter: Filter, vocabulary: Vocabulary): Clause {
  if (!isObject(filter) || Object.keys(filter).length === 0) {
    throw refuse("a filter names one attribute or more; omit it to search everything");
  }
  const constraints = Object.entries(filter).map(
    ([path, value]): [string, Record<string, unknown>] => {
      if (!isName(path)) {
        throw refuse(
          `invalid attribute path '${path}'; use dotted names such as 'topics' or ` +
            "'document.title'",
        );
      }
      const constraint = isObject(value) ? value : { eq: value };
      const names = Object.keys(constraint);
      const unknown = names.filter((name) => !OPERATORS.includes(name));
      if (unknown.length > 0) {
        throw refuse(
          `unknown operator(s) ${unknown.join(", ")}; valid operators: ` +
            OPERATORS.join(", "),
        );
      }
      if (names.every((name) => name === INSENSITIVE)) {
        throw refuse(`the constraint on '${path}' needs at least one operator`);
      }
      return [path, constraint];
    },
  );

  const names = new Set([...vocabulary.paths].map(bare));
  const clauses: Clause[] = [];
  const onChunks: Clause[] = [];
  for (const [path, constraint] of constraints) {
    if (path === GROUP) throw refuse(`the field '${GROUP}' is not in the SDK`);
    const field = FIELDS.get(path);
    // `under` is answered by the graph, even when no passage has a subject.
    const graph = Object.keys(constraint).join() === "under";
    if (!field && !graph && !names.has(bare(path))) {
      throw refuse(
        `unknown attribute '${path}'; valid attributes: ` +
          valid(path, [...FIELDS.keys(), ...names]),
      );
    }
    const insensitive = Boolean(constraint[INSENSITIVE]);
    for (const [operator, value] of Object.entries(constraint)) {
      if (operator === INSENSITIVE) continue;
      if (operator === "under") clauses.push(under(path, value, vocabulary.concepts));
      else if (field) onChunks.push(onField(path, field, operator, value, insensitive));
      else {
        const paths = storedPaths(path, vocabulary.paths);
        clauses.push(onAttribute(paths, operator, value, insensitive));
      }
    }
  }
  if (onChunks.length > 0) {
    // One scan for all the conditions on the fields.
    onChunks.sort((a, b) => Number(isExpression(a)) - Number(isExpression(b)));
    const all = join(onChunks, " AND ");
    clauses.push(sql`chunk_id IN (SELECT chunk_id FROM chunks WHERE ${all})`);
  }
  return join(clauses, " AND ");
}

function isExpression(clause: Clause): boolean {
  return clause.text.startsWith("regexp_matches(");
}

/** The name of an attribute, without the marks of its path. */
export function bare(path: string): string {
  return path.replace(/^\$\./, "").replace(/\[\*\]$/, "");
}

/** The stored paths of an attribute: some documents can have a value, others a list. */
function storedPaths(path: string, known: ReadonlySet<string>): string[] {
  const full = path.startsWith("$.") ? path : `$.${path}`;
  const list = `${full}[*]`;
  if (known.has(full) && known.has(list)) return [full, list];
  return [full !== path && known.has(list) ? list : full];
}

function onAttribute(
  paths: string[],
  operator: string,
  value: unknown,
  insensitive: boolean,
): Clause {
  const from = sql`SELECT chunk_id FROM chunk_attributes AS a WHERE a.path IN (${list(paths)})`;
  if (operator === "exists") {
    if (typeof value !== "boolean") throw refuse("'exists' takes true or false");
    return value ? sql`chunk_id IN (${from})` : sql`chunk_id NOT IN (${from})`;
  }
  if (operator === "type") {
    if (typeof value !== "string") {
      throw refuse("'type' takes the name of a type, such as 'number'");
    }
    return sql`chunk_id IN (${from} AND a.type = ${value})`;
  }
  const values = valuesOf(operator, value);
  if (operator === "all") {
    const each = values.map((one) => onAttribute(paths, "eq", one, insensitive));
    return join(each, " AND ");
  }
  if (TEXT.has(operator)) {
    const types = raw(insensitive ? "'string'" : "'string', 'date'");
    const condition = onText(operator, "a.value", value, insensitive);
    return sql`chunk_id IN (${from} AND a.type IN (${types}) AND ${condition})`;
  }
  const negative = operator === "ne" || operator === "nin";
  // Each type has its own column, and a value never matches another type.
  values.forEach(bind); // Refuses the values of any other type.
  const groups = ["string", "number", "boolean"].map(
    (type) => [type, values.filter((one) => typeof one === type)] as const,
  );
  const present = groups.filter(([, group]) => group.length > 0);
  const matches = present.map(([type, group]) => {
    let column = "a.value";
    let types = "'string', 'date'";
    let wanted = group;
    if (type !== "string") {
      column = type === "number" ? "a.num" : "a.flag";
      types = `'${type}'`;
    } else if (insensitive) {
      column = "lower(a.value)";
      types = "'string'";
      wanted = group.map((one) => String(one).toLowerCase());
    }
    const condition = compare(column, operator, wanted.map(bind));
    const found = sql`${from} AND a.type IN (${raw(types)}) AND ${condition}`;
    // One value that matches excludes a list, and so does the lack of a value.
    return negative
      ? sql`chunk_id IN (${from}) AND chunk_id NOT IN (${found})`
      : sql`chunk_id IN (${found})`;
  });
  return join(matches, negative ? " AND " : " OR ");
}

function onField(
  name: string,
  { column, kind }: { column: string; kind: Kind },
  operator: string,
  value: unknown,
  insensitive: boolean,
): Clause {
  const operators = [...EQUALITY, ...(kind === "text" ? TEXT : ORDER).keys()];
  if (!operators.includes(operator)) {
    throw refuse(
      `operator '${operator}' does not apply to '${name}'; valid operators: ` +
        operators.join(", "),
    );
  }
  if (TEXT.has(operator)) return onText(operator, column, value, insensitive);
  let values = valuesOf(operator, value).map((one) => fieldValue(name, kind, one));
  if (name === "locator" && EQUALITY.includes(operator)) {
    // A tool can give the path of a file without its scheme.
    values = values.map((one) => bind(asLocator(String(one.params[0]))));
  }
  if (insensitive && kind === "text") {
    column = `lower(${column})`;
    values = values.map((one) => sql`lower(${one})`);
  }
  const condition = compare(column, operator, values);
  return operator === "ne" || operator === "nin" ? sql`NOT (${condition})` : condition;
}

/** A condition on a text: how it starts, what it contains or matches. */
function onText(
  operator: string,
  column: string,
  value: unknown,
  insensitive: boolean,
): Clause {
  if (typeof value !== "string") {
    throw refuse(`operator '${operator}' takes a text, not ${show(value)}`);
  }
  if (operator === "matches") {
    if (value === "") {
      throw refuse("operator 'matches' takes an expression that is not empty");
    }
    // Never in lowercase, which would change the classes of characters.
    const option = raw(insensitive ? ", 'i'" : "");
    return sql`regexp_matches(${raw(column)}, ${value}${option})`;
  }
  const name = raw(TEXT.get(operator)!);
  return insensitive
    ? sql`${name}(lower(${raw(column)}), lower(${value}))`
    : sql`${name}(${raw(column)}, ${value})`;
}

/**
 * What to do about an expression that DuckDB refuses, or nothing for another
 * error. The texts are those of `duckdb_vectors.filters`.
 */
export function refusedExpression(error: unknown): KnowledgeBaseError | undefined {
  const message = error instanceof Error ? error.message : String(error);
  const reason = /Invalid Input Error: (.*)/s.exec(message)?.[1];
  if (reason === undefined) return undefined;
  const cut = reason.indexOf(": ");
  const kind = cut < 0 ? reason : reason.slice(0, cut);
  const part = cut < 0 ? "" : reason.slice(cut + 2);
  const asText = "put a backslash before it to find it as text, or use 'contains'";
  const wider = "match a wider pattern, or add a condition 'contains'";
  const because = (text: string) =>
    new KnowledgeBaseError("filter", text, { cause: error });
  if (part === "(?=" || part === "(?!") {
    return because(`lookahead '${part}' is not supported by 'matches': ${wider}`);
  }
  if (part === "(?<") {
    return because(
      `lookbehind '(?<' is not supported by 'matches': ${wider}. ` +
        "A group with a name is written '(?P<name>...)'",
    );
  }
  if (part === "(?>") {
    return because(
      "atomic group '(?>' is not supported by 'matches': write '(?:...)'",
    );
  }
  switch (kind) {
    case "invalid perl operator":
      return because(
        `'${part}' is not supported by 'matches': the options are '(?i)', ` +
          "'(?m)' and '(?s)'",
      );
    case "invalid escape sequence":
      return because(
        /^\\\d+$/.test(part)
          ? `backreference '${part}' is not supported by 'matches': write the ` +
              "repeated text, or match a wider pattern"
          : `'${part}' is not an escape of 'matches': to find it as text, use ` +
              "'contains'",
      );
    case "bad repetition operator":
      return because(
        `'${part}' is not supported by 'matches': keep one repetition, as in 'a+'`,
      );
    case "invalid repetition size":
      return because(
        `'${part}' is too large for 'matches': 1,000 repetitions at most`,
      );
    case "no argument for repetition operator":
      return because(`'${part}' has nothing to repeat in 'matches': ${asText}`);
    case "missing )":
    case "unexpected )":
    case "missing ]": {
      const sign = kind === "missing ]" ? "[" : "( or )";
      return because(
        `${kind} in the expression of 'matches': for the sign ${sign}, ${asText}`,
      );
    }
  }
  return because(
    `'matches' cannot read the expression, ${reason}: to find a text, use 'contains'`,
  );
}

/** Whether a filter has an expression, which only DuckDB can check. */
export function hasExpression(filter: Filter | undefined): boolean {
  return Object.values(filter ?? {}).some((one) => isObject(one) && "matches" in one);
}

function fieldValue(name: string, kind: Kind, value: unknown): Clause {
  if (kind === "time") {
    const time = moment(value);
    if (time !== undefined) return sql`${time}::TIMESTAMP`;
    throw refuse(
      `'${name}' takes an ISO 8601 time such as '2026-12-22T21:00:00Z', not ` +
        show(value),
    );
  }
  if (typeof value !== (kind === "text" ? "string" : "number")) {
    throw refuse(`'${name}' takes a ${kind}, not ${show(value)}`);
  }
  return bind(value);
}

/** For a negative operator, the condition of what to exclude. */
function compare(column: string, operator: string, values: Clause[]): Clause {
  const [first] = values as [Clause];
  const sign = ORDER.get(operator);
  if (sign) return sql`${raw(`${column} ${sign}`)} ${first}`;
  return sql`${raw(column)} IN (${join(values, ", ", false)})`;
}

/** The passages about a concept or a narrower one, at any depth. */
function under(
  path: string,
  value: unknown,
  concepts: ReadonlyMap<string, string> | undefined,
): Clause {
  if (bare(path) !== SUBJECT) {
    throw refuse(`operator 'under' applies to '${SUBJECT}', not to '${path}'`);
  }
  if (typeof value !== "string") throw refuse("'under' takes the name of one concept");
  if (!concepts) {
    throw refuse(
      "operator 'under' needs the concepts of a SKOS scheme, and the file has none",
    );
  }
  const iri =
    concepts.get(value) ?? [...concepts.values()].find((known) => known === value);
  if (iri === undefined) {
    throw refuse(
      `unknown concept '${value}'; valid concepts: ${valid(value, concepts.keys())}`,
    );
  }
  // `UNION` drops the concepts already seen, so a cycle ends.
  return sql`chunk_id IN (
    WITH RECURSIVE branch(iri) AS (
      SELECT ${iri} UNION
      SELECT e.from_iri FROM concept_edges AS e
      JOIN branch ON e.to_iri = branch.iri WHERE e.kind = 'broader'
    )
    SELECT chunk_id FROM chunk_subjects WHERE iri IN (SELECT iri FROM branch))`;
}

/** The short name of each concept: the longest prefix, as `Scheme.compact` does. */
export function conceptIris(
  prefixes: Record<string, string>,
  iris: Iterable<string>,
): Map<string, string> {
  // At the same length, the last prefix in the order of the letters.
  const longest = Object.entries(prefixes).sort(
    ([a, x], [b, y]) => y.length - x.length || (a < b ? 1 : -1),
  );
  const compact = (iri: string) => {
    for (const [prefix, namespace] of longest) {
      const local = iri.slice(namespace.length);
      if (iri.startsWith(namespace) && /^[\p{L}\p{N}_.-]*$/u.test(local)) {
        return `${prefix}:${local}`;
      }
    }
    return iri;
  };
  return new Map([...iris].map((iri) => [compact(iri), iri]));
}

const DATE = /^(\d{4})(-?)(\d\d)\2(\d\d)(?:[^](.+))?$/;
const CLOCK = /^(\d\d)(?:(:?)(\d\d)(?:\2(\d\d)(?:[.,](\d+))?)?)?$/;
const OFFSET = /^(.+?)(?:Z|([+-])(\d\d)(?::?(\d\d))?)$/;

/**
 * A time as DuckDB stores it, in UTC when it has an offset, or nothing when it is
 * wrong. `Date` alone drops the microseconds, and turns February 30 into March 2.
 */
export function moment(value: unknown): string | undefined {
  const date = typeof value === "string" ? DATE.exec(value) : null;
  if (!date) return undefined;
  const [year, month, day] = [date[1], date[3], date[4]].map(Number) as Numbers;
  const zone = date[5] === undefined ? null : OFFSET.exec(date[5]);
  const clock = CLOCK.exec(zone?.[1] ?? date[5] ?? "00");
  if (!clock) return undefined;
  const [hour, minute, second] = [clock[1], clock[3], clock[4]].map((part) =>
    Number(part ?? 0),
  ) as Numbers;
  const [hours, minutes] = [Number(zone?.[3] ?? 0), Number(zone?.[4] ?? 0)];
  if (Math.max(hour, hours) > 23 || Math.max(minute, second, minutes) > 59) {
    return undefined;
  }
  const time = new Date(0);
  time.setUTCFullYear(year, month - 1, day);
  if (year < 1 || time.getUTCMonth() !== month - 1 || time.getUTCDate() !== day) {
    return undefined;
  }
  const offset = (hours * 60 + minutes) * (zone?.[2] === "-" ? -1 : 1);
  time.setUTCHours(hour, minute - offset, second);
  const micros = (clock[5] ?? "").slice(0, 6).padEnd(6, "0");
  return `${time.toISOString().slice(0, 19).replace("T", " ")}.${micros}`;
}
type Numbers = [number, number, number];

/** The valid names, the closest first when there are many. */
export function valid(name: string, names: Iterable<string>): string {
  const sorted = [...new Set(names)].sort();
  if (sorted.length <= MAX_NAMES) return sorted.join(", ");
  const shown = [...new Set([...closest(name, sorted, MAX_NAMES), ...sorted])];
  return `${shown.slice(0, MAX_NAMES).join(", ")}, and ${sorted.length - MAX_NAMES} more`;
}

function valuesOf(operator: string, value: unknown): unknown[] {
  if (!["in", "nin", "all"].includes(operator)) return [value];
  if (!Array.isArray(value) || value.length === 0) {
    throw refuse(`'${operator}' takes a list of one value or more`);
  }
  return value;
}

/** Builds a clause: a clause in it is a part of the text, and a text is a value. */
function sql(parts: TemplateStringsArray, ...values: (Clause | string)[]): Clause {
  let text = parts[0]!;
  const params: Scalar[] = [];
  values.forEach((value, i) => {
    const clause = typeof value === "string" ? bind(value) : value;
    text += clause.text + parts[i + 1]!;
    params.push(...clause.params);
  });
  return { text, params };
}

/** A parameter with its type: DuckDB would round 0.5 to compare it with a position. */
function bind(value: unknown): Clause {
  if (typeof value === "string") return { text: "?::VARCHAR", params: [value] };
  if (typeof value === "boolean") return { text: "?::BOOLEAN", params: [value] };
  if (typeof value === "number" && Number.isFinite(value)) {
    return { text: "?::DOUBLE", params: [value] };
  }
  throw refuse(`unsupported value ${show(value)}; use a string, number or boolean`);
}

/** A text of this module, never one of a filter. */
function raw(text: string): Clause {
  return { text, params: [] };
}

function list(values: string[]): Clause {
  return join(values.map(bind), ", ", false);
}

function join(clauses: Clause[], separator: string, enclosed = true): Clause {
  return {
    text: clauses.map(({ text }) => (enclosed ? `(${text})` : text)).join(separator),
    params: clauses.flatMap(({ params }) => params),
  };
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function show(value: unknown): string {
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function refuse(message: string): KnowledgeBaseError {
  return new KnowledgeBaseError("filter", message);
}
