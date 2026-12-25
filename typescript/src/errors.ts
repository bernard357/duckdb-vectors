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
  | "closed";

/** The only error that the SDK throws. Its message says what to do. */
export class KnowledgeBaseError extends Error {
  readonly code: ErrorCode;

  constructor(code: ErrorCode, message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "KnowledgeBaseError";
    this.code = code;
  }
}
