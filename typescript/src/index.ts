/** What an application imports. */
export { type Files, openKnowledgeBase, type ReadableKnowledgeBase } from "./client.ts";
export { type ErrorCode, KnowledgeBaseError } from "./errors.ts";
export type {
  Chunk,
  DocumentEntry,
  DocumentText,
  ReadOptions,
  SearchHit,
  SearchOptions,
} from "./types.ts";
