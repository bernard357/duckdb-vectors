/** What a program can test when the SDK fails. */
export type ErrorCode =
  // The file cannot be used: build it again with the Python package.
  | "empty"
  | "schema"
  | "dimensions"
  | "model"
  | "keyword-index"
  // A newer release built the file: upgrade the SDK.
  | "newer"
  // The call is wrong: the message tells an agent how to correct it.
  | "filter"
  | "reference"
  // The site or the application is wrong.
  | "start"
  | "closed"
  // In Node: the manifest, the DuckDB extension or the files must be repaired.
  | "manifest"
  | "extension"
  | "read-only"
  // In Node: another program has the knowledge base. Try again.
  | "busy"
  // In Node: the memory refuses the call, and nothing is written.
  | "no-memory"
  | "outside"
  | "invalid"
  | "unknown-note"
  | "ambiguous";

/** The only error that the SDK throws. Its message says what to do. */
export class KnowledgeBaseError extends Error {
  readonly code: ErrorCode;

  constructor(code: ErrorCode, message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "KnowledgeBaseError";
    this.code = code;
  }
}
