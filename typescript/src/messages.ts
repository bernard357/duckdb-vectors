/** What the page and the worker of the SDK say to each other. */
import type { ErrorCode } from "./errors.ts";
import type {
  Attribute,
  DocumentEntry,
  DocumentText,
  Embedder,
  ReadOptions,
  SearchHit,
  SearchOptions,
} from "./types.ts";

/** The functions of the worker. A knowledge base is a number, given by `open`. */
export interface Commands {
  open(files: {
    database: string | Uint8Array<ArrayBuffer>;
    /** The address of a model, or the description of the one of the application. */
    model: string | Pick<Embedder, "model" | "dimensions">;
    engine: string;
  }): Promise<number>;
  search(
    kb: number,
    text: string,
    options?: SearchOptions,
    embedding?: number[],
  ): Promise<SearchHit[]>;
  read(kb: number, reference: string, options?: ReadOptions): Promise<DocumentText>;
  documents(kb: number): Promise<DocumentEntry[]>;
  attributes(kb: number): Promise<Attribute[]>;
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
  | { id: number; error: { code: ErrorCode; message: string } };
