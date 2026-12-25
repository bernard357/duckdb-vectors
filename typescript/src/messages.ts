/** What the page and the worker of the SDK say to each other. */
import type { ErrorCode } from "./errors.ts";
import type {
  DocumentEntry,
  DocumentText,
  ReadOptions,
  SearchHit,
  SearchOptions,
} from "./types.ts";

/** The functions of the worker. A knowledge base is a number, given by `open`. */
export interface Commands {
  open(files: { database: string; model: string; engine: string }): Promise<number>;
  search(
    kb: number,
    text: string,
    options?: Omit<SearchOptions, "filter">,
  ): Promise<SearchHit[]>;
  read(kb: number, reference: string, options?: ReadOptions): Promise<DocumentText>;
  documents(kb: number): Promise<DocumentEntry[]>;
  close(kb: number): Promise<void>;
}

export interface Call {
  id: number;
  command: keyof Commands;
  args: unknown[];
}

/** An error does not keep its class from a worker to a page, so it is described. */
export type Answer =
  | { id: number; value: unknown }
  | { id: number; error: { code?: ErrorCode; message: string } };
