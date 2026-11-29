export const ACCEPT = ".csv,.tsv,.xlsx,.parquet";
const EXTENSIONS = [".csv", ".tsv", ".xlsx", ".parquet"];
export const DEFAULT_LIMIT_MB = 200;

/** Client-side check before uploading; the API enforces the real per-workspace limit. */
export function checkFile(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!EXTENSIONS.some((ext) => name.endsWith(ext)))
    return "Upload a CSV, TSV, Excel (.xlsx) or Parquet file.";
  if (file.size > DEFAULT_LIMIT_MB * 1024 * 1024)
    return `This file is larger than ${DEFAULT_LIMIT_MB} MB.`;
  return null;
}
