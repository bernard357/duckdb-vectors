/** What a program imports in Node: a knowledge base on disk, and its memory. */
import { Base } from "./base.ts";
import { findManifest, readSettings } from "./manifest.ts";
import {
  indexNotes,
  type IndexNotesAnswer,
  recall,
  type RecallAnswer,
  type RecallArguments,
  remember,
  type RememberAnswer,
  type RememberArguments,
} from "./memory.ts";
import {
  describeDatabase,
  type DescribeDatabaseAnswer,
  listChunks,
  type ListChunksAnswer,
  type ListChunksArguments,
  readDocument,
  type ReadDocumentAnswer,
  type ReadDocumentArguments,
  search,
  type SearchAnswer,
  type SearchArguments,
} from "./tools.ts";

export { type ErrorCode, KnowledgeBaseError } from "../errors.ts";
export type { Constraint, Filter, Scalar } from "../types.ts";
export type {
  CloseNote,
  IndexNotesAnswer,
  RecallAnswer,
  RecallArguments,
  RecalledNote,
  RememberAnswer,
  RememberArguments,
  RememberedNote,
} from "./memory.ts";
export { fetchModel, type FetchModelOptions } from "./model.ts";
export type { Kind, Links, LinkType, NoteIn, Status } from "./notes.ts";
export type {
  DescribeDatabaseAnswer,
  Hit,
  ListChunksAnswer,
  ListChunksArguments,
  ListedChunk,
  Profile,
  ReadDocumentAnswer,
  ReadDocumentArguments,
  SearchAnswer,
  SearchArguments,
} from "./tools.ts";

export interface OpenMemoryBaseOptions {
  /**
   * The manifest, or its folder. By default, `DUCKDB_VECTORS_MANIFEST`, then the
   * nearest `.duckdb-vectors.yaml` from the current folder up.
   */
  manifest?: string;
}

/**
 * The tools of the MCP server, with the same names, arguments and answers. The file is
 * open during a call only, so that Python and other programs can use it between two.
 * A refusal is a `KnowledgeBaseError`, whose message tells an agent what to correct.
 */
export interface MemoryBase {
  /** What the knowledge base covers. */
  describe_database(): Promise<DescribeDatabaseAnswer>;
  /** The passages that best answer a question. */
  search(given: SearchArguments): Promise<SearchAnswer>;
  /** Every passage that matches, by page. */
  list_chunks(given?: ListChunksArguments): Promise<ListChunksAnswer>;
  /** The original text of a document. */
  read_document(given: ReadDocumentArguments): Promise<ReadDocumentAnswer>;
  /** The notes that answer a question, or the latest ones. */
  recall(given?: RecallArguments): Promise<RecallAnswer>;
  /** Keeps notes: all are written, or none. */
  remember(given: RememberArguments): Promise<RememberAnswer>;
  /** Puts in the index the notes that a person changed. It is not an MCP tool. */
  index_notes(): Promise<IndexNotesAnswer>;
}

/** Reads the manifest. The database and the model are opened by the calls. */
export async function openMemoryBase({
  manifest,
}: OpenMemoryBaseOptions = {}): Promise<MemoryBase> {
  const base = new Base(readSettings(findManifest(manifest)));
  return {
    describe_database: () => describeDatabase(base),
    search: (given) => search(base, given),
    list_chunks: (given) => listChunks(base, given),
    read_document: (given) => readDocument(base, given),
    recall: (given) => recall(base, given),
    remember: (given) => remember(base, given),
    index_notes: () => indexNotes(base),
  };
}
