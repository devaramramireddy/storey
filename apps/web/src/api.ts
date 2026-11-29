export type Role = "owner" | "editor" | "steward" | "viewer";

export interface Workspace {
  id: string;
  name: string;
  role: Role;
}

export interface Me {
  user: { id: string; email: string | null; display_name: string | null };
  workspaces: Workspace[];
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

/** Turns FastAPI error bodies into one plain-English message. */
function messageFrom(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    const msg = String((detail[0] as { msg?: unknown }).msg ?? "");
    return msg.replace(/^Value error, /, "") || "Please check what you entered";
  }
  return `Request failed (${status})`;
}

export type ColumnType = "string" | "integer" | "decimal" | "boolean" | "date" | "datetime";
export const COLUMN_TYPES: ColumnType[] = [
  "string",
  "integer",
  "decimal",
  "boolean",
  "date",
  "datetime",
];

export interface ColumnProposal {
  name: string;
  original_name: string;
  type: ColumnType;
  nullable: boolean;
  sample: (string | null)[];
  warnings: string[];
  format: string | null;
  classification?: Level;
  pii_type?: PiiType | null;
  quasi_identifier?: boolean;
}

export type Level = "public" | "internal" | "confidential" | "restricted";
export const LEVELS: Level[] = ["public", "internal", "confidential", "restricted"];
export type PiiType =
  | "name"
  | "email"
  | "phone"
  | "national_id"
  | "passport"
  | "iban"
  | "credit_card"
  | "address"
  | "date_of_birth"
  | "ip_address";

export interface ClassifiedColumn {
  name: string;
  type: ColumnType;
  classification: Level;
  pii_type: PiiType | null;
  quasi_identifier: boolean;
  detected_classification: Level;
  detected_pii_type: PiiType | null;
  source: "detected" | "user";
  reviewed: boolean;
}

export interface TableProposal {
  key: string;
  label: string;
  sheet: string | null;
  row_count: number;
  warnings: string[];
  columns: ColumnProposal[];
}

export type UploadStatus =
  "pending" | "processing" | "awaiting_confirmation" | "building" | "ready" | "failed";

export interface Upload {
  id: string;
  filename: string;
  size_bytes: number;
  status: UploadStatus;
  error: string | null;
  proposal: { format: string; tables: TableProposal[] } | null;
  dataset_id: string | null;
  created_at: string;
}

export interface Dataset {
  id: string;
  name: string;
  pinned: boolean;
  current_snapshot: {
    id: string;
    row_count: number;
    created_at: string;
    columns: { name: string; original_name: string; type: ColumnType }[];
  } | null;
  needs_review: number;
}

export interface DatasetDetail extends Dataset {
  columns: ClassifiedColumn[];
}

export interface ClassifyBody {
  classification: Level;
  pii_type: PiiType | null;
  reason?: string;
}

export interface ConfirmBody {
  table_key: string;
  dataset: { new_name: string } | { dataset_id: string };
  columns: { source: string; name: string; type: ColumnType; include: boolean }[];
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export interface Api {
  fetchMe(): Promise<Me>;
  fetchWorkspace(id: string): Promise<Workspace>;
  createWorkspace(name: string): Promise<Workspace>;
  listDatasets(workspaceId: string): Promise<Dataset[]>;
  getUpload(workspaceId: string, uploadId: string): Promise<Upload>;
  uploadFile(
    workspaceId: string,
    file: File,
    onProgress?: (fraction: number) => void,
  ): Promise<Upload>;
  confirmUpload(workspaceId: string, uploadId: string, body: ConfirmBody): Promise<Upload>;
  getDataset(workspaceId: string, datasetId: string): Promise<DatasetDetail>;
  classifyColumn(
    workspaceId: string,
    datasetId: string,
    column: string,
    body: ClassifyBody,
  ): Promise<ClassifiedColumn>;
  markReviewed(workspaceId: string, datasetId: string): Promise<DatasetDetail>;
}

export function createApi(baseUrl: string, getToken: () => Promise<string | null>): Api {
  async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const token = await getToken();
    const headers = new Headers(init.headers);
    headers.set("Accept", "application/json");
    if (init.body) headers.set("Content-Type", "application/json");
    if (token) headers.set("Authorization", `Bearer ${token}`);
    const response = await fetch(`${baseUrl}${path}`, { ...init, headers });
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, messageFrom(response.status, body));
    return body as T;
  }

  return {
    fetchMe: () => request<Me>("/me"),
    fetchWorkspace: (id) => request<Workspace>(`/workspaces/${encodeURIComponent(id)}`),
    createWorkspace: (name) =>
      request<Workspace>("/workspaces", { method: "POST", body: JSON.stringify({ name }) }),
    listDatasets: (ws) => request<Dataset[]>(`/workspaces/${encodeURIComponent(ws)}/datasets`),
    getDataset: (ws, id) =>
      request<DatasetDetail>(
        `/workspaces/${encodeURIComponent(ws)}/datasets/${encodeURIComponent(id)}`,
      ),
    classifyColumn: (ws, id, column, body) =>
      request<ClassifiedColumn>(
        `/workspaces/${encodeURIComponent(ws)}/datasets/${encodeURIComponent(id)}/columns/${encodeURIComponent(column)}`,
        { method: "PATCH", body: JSON.stringify(body) },
      ),
    markReviewed: (ws, id) =>
      request<DatasetDetail>(
        `/workspaces/${encodeURIComponent(ws)}/datasets/${encodeURIComponent(id)}/columns/review`,
        { method: "POST" },
      ),
    getUpload: (ws, id) =>
      request<Upload>(`/workspaces/${encodeURIComponent(ws)}/uploads/${encodeURIComponent(id)}`),
    confirmUpload: (ws, id, body) =>
      request<Upload>(
        `/workspaces/${encodeURIComponent(ws)}/uploads/${encodeURIComponent(id)}/confirm`,
        { method: "POST", body: JSON.stringify(body) },
      ),
    uploadFile: async (ws, file, onProgress) => {
      const token = await getToken();
      return new Promise<Upload>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("POST", `${baseUrl}/workspaces/${encodeURIComponent(ws)}/uploads`);
        if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable) onProgress?.(e.loaded / e.total);
        };
        xhr.onload = () => {
          const body = parseJson(xhr.responseText);
          if (xhr.status >= 200 && xhr.status < 300) resolve(body as Upload);
          else reject(new ApiError(xhr.status, messageFrom(xhr.status, body)));
        };
        xhr.onerror = () => reject(new ApiError(0, "The upload failed. Check your connection."));
        const form = new FormData();
        form.append("file", file);
        xhr.send(form);
      });
    },
  };
}
