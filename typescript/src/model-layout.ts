/** The files of a static model, as the command writes them and a page reads them. */

/** `model.json`: where the row of each token is. */
export interface ModelLayout {
  /** The identifier that the database records. */
  model: string;
  /** Width of a row, in 32-bit floats. */
  dimensions: number;
  rows: number;
  rowsPerPart: number;
  /** Rows by partial request, a whole file at a time, or one file at the start. */
  access: "range" | "part" | "whole";
}

export const LAYOUT_FILE = "model.json";
export const TOKENIZER_FILES = ["tokenizer.json", "tokenizer_config.json"] as const;
export const BYTES_PER_VALUE = 4;

export function partName(part: number): string {
  return `table-${String(part).padStart(5, "0")}.bin`;
}
