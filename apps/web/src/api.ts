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
  if (detail && typeof detail === "object" && "message" in detail)
    return String((detail as { message: unknown }).message);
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

export type FieldType = "number" | "string" | "boolean" | "date" | "datetime";
export type MeasureFormat = "number" | "currency" | "percent";

export interface ModelMeasure {
  id: string;
  dataset_id: string;
  name: string;
  formula: string;
  description: string;
  format: MeasureFormat;
  decimals: number;
  currency: string | null;
  version: number;
  certified: boolean;
}

export interface ModelDataset {
  id: string;
  name: string;
  columns: { name: string; type: FieldType; classification: Level }[];
  calculated: { id: string; name: string; formula: string; type: FieldType }[];
  measures: ModelMeasure[];
  errors: string[];
}

export interface ModelRelationship {
  id: string;
  from_dataset_id: string;
  from_column: string;
  to_dataset_id: string;
  to_column: string;
  cardinality: "many_to_one" | "one_to_one";
}

export interface SemanticModel {
  datasets: ModelDataset[];
  relationships: ModelRelationship[];
  functions: { name: string; description: string }[];
}

export interface FormulaCheck {
  ok: boolean;
  kind: "column" | "measure" | null;
  type: FieldType | null;
  error: { message: string; start: number; end: number } | null;
}

export interface QueryResult {
  columns: string[];
  rows: (string | number | boolean | null)[][];
  truncated?: boolean;
}

export interface MeasureBody {
  dataset_id: string;
  name: string;
  formula: string;
  description: string;
  format: MeasureFormat;
  decimals: number;
  currency: string | null;
}

export type RelationshipBody = Omit<ModelRelationship, "id">;

export interface SemanticQueryBody {
  dataset_id: string;
  measures?: string[];
  dimensions?: { field: string; grain?: "day" | "week" | "month" | "quarter" | "year" }[];
  filters?: { field: string; op: string; values: (string | number | boolean)[] }[];
  sort?: [string, "asc" | "desc"][];
  limit?: number;
}

export interface DashboardSummary {
  id: string;
  name: string;
  updated_at: string;
}

export interface DashboardRecord extends DashboardSummary {
  spec: import("@storey/dashboard-spec").Dashboard;
  revision: number;
}

export interface DashboardVersionInfo {
  number: number;
  note: string;
  created_at: string;
}

export type WidgetResult = { columns: string[]; rows: unknown[][] } | { error: string };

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
  getModel(workspaceId: string): Promise<SemanticModel>;
  checkFormula(workspaceId: string, datasetId: string, formula: string): Promise<FormulaCheck>;
  previewFormula(
    workspaceId: string,
    datasetId: string,
    formula: string,
  ): Promise<QueryResult & { kind: "column" | "measure" }>;
  createMeasure(workspaceId: string, body: MeasureBody): Promise<ModelMeasure>;
  deleteMeasure(workspaceId: string, measureId: string): Promise<void>;
  createCalculated(
    workspaceId: string,
    datasetId: string,
    body: { name: string; formula: string },
  ): Promise<unknown>;
  deleteCalculated(workspaceId: string, datasetId: string, fieldId: string): Promise<void>;
  createRelationship(workspaceId: string, body: RelationshipBody): Promise<ModelRelationship>;
  deleteRelationship(workspaceId: string, relationshipId: string): Promise<void>;
  runQuery(workspaceId: string, body: SemanticQueryBody): Promise<QueryResult>;
  listDashboards(ws: string): Promise<DashboardSummary[]>;
  createDashboard(ws: string, name: string): Promise<DashboardRecord>;
  getDashboard(ws: string, id: string): Promise<DashboardRecord>;
  deleteDashboard(ws: string, id: string): Promise<void>;
  saveDashboardSpec(
    ws: string,
    id: string,
    spec: DashboardRecord["spec"],
    revision: number,
  ): Promise<DashboardRecord>;
  listDashboardVersions(ws: string, id: string): Promise<DashboardVersionInfo[]>;
  createDashboardVersion(ws: string, id: string, note: string): Promise<DashboardVersionInfo>;
  restoreDashboardVersion(ws: string, id: string, n: number): Promise<DashboardRecord>;
  dashboardData(
    ws: string,
    id: string,
    pageId: string,
    filters: Record<string, { values?: unknown[]; from?: string; to?: string }>,
  ): Promise<{ widgets: Record<string, WidgetResult> }>;
  filterOptions(
    ws: string,
    id: string,
    widgetId: string,
  ): Promise<{ values?: unknown[]; min?: string | null; max?: string | null }>;
  checkPublish(ws: string, id: string, body: PublishSettings): Promise<PublishCheck>;
  publish(ws: string, id: string, body: PublishBody): Promise<PublicationInfo>;
  getPublication(ws: string, id: string): Promise<PublicationInfo | null>;
  setPublicationChat(
    ws: string,
    id: string,
    body: { enabled: boolean; monthly_token_budget: number },
  ): Promise<PublicationInfo>;
  unpublish(ws: string, id: string): Promise<void>;
}

export type Visibility = "private" | "invited" | "public";

export interface PublishSettings {
  visibility: Visibility;
  k: number;
}

export interface PublishBody extends PublishSettings {
  emails: string[];
  confirm_row_level: boolean;
}

export interface PrivacyIssue {
  widget_id: string;
  column: string;
  message: string;
  blocking: boolean;
  dataset_id: string;
}

export interface PublishCheck {
  issues: PrivacyIssue[];
  row_level_tables: { widget_id: string; title: string; columns: string[] }[];
  combinations: number;
  max_combinations: number;
}

export interface PublicationInfo {
  slug: string;
  status: "building" | "live" | "failed" | "unpublished";
  visibility: Visibility;
  k: number;
  url: string;
  error?: string | null;
  emails?: string[];
  chat_enabled?: boolean;
  monthly_token_budget?: number;
}

const wsPath = (ws: string) => `/workspaces/${encodeURIComponent(ws)}`;
const dashPath = (ws: string, id: string) => `${wsPath(ws)}/dashboards/${encodeURIComponent(id)}`;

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
    getModel: (ws) => request<SemanticModel>(`${wsPath(ws)}/model`),
    checkFormula: (ws, datasetId, formula) =>
      request<FormulaCheck>(`${wsPath(ws)}/formulas/check`, {
        method: "POST",
        body: JSON.stringify({ dataset_id: datasetId, formula }),
      }),
    previewFormula: (ws, datasetId, formula) =>
      request(`${wsPath(ws)}/formulas/preview`, {
        method: "POST",
        body: JSON.stringify({ dataset_id: datasetId, formula }),
      }),
    createMeasure: (ws, body) =>
      request<ModelMeasure>(`${wsPath(ws)}/measures`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    deleteMeasure: async (ws, id) => {
      await request(`${wsPath(ws)}/measures/${encodeURIComponent(id)}`, { method: "DELETE" });
    },
    createCalculated: (ws, datasetId, body) =>
      request(`${wsPath(ws)}/datasets/${encodeURIComponent(datasetId)}/calculated-fields`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    deleteCalculated: async (ws, datasetId, id) => {
      await request(
        `${wsPath(ws)}/datasets/${encodeURIComponent(datasetId)}/calculated-fields/${encodeURIComponent(id)}`,
        { method: "DELETE" },
      );
    },
    createRelationship: (ws, body) =>
      request<ModelRelationship>(`${wsPath(ws)}/relationships`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    deleteRelationship: async (ws, id) => {
      await request(`${wsPath(ws)}/relationships/${encodeURIComponent(id)}`, { method: "DELETE" });
    },
    listDashboards: (ws) => request<DashboardSummary[]>(`${wsPath(ws)}/dashboards`),
    createDashboard: (ws, name) =>
      request<DashboardRecord>(`${wsPath(ws)}/dashboards`, {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    getDashboard: (ws, id) => request<DashboardRecord>(`${dashPath(ws, id)}`),
    deleteDashboard: async (ws, id) => {
      await request(`${dashPath(ws, id)}`, { method: "DELETE" });
    },
    saveDashboardSpec: (ws, id, spec, revision) =>
      request<DashboardRecord>(`${dashPath(ws, id)}/spec`, {
        method: "PUT",
        body: JSON.stringify({ spec, revision }),
      }),
    listDashboardVersions: (ws, id) =>
      request<DashboardVersionInfo[]>(`${dashPath(ws, id)}/versions`),
    createDashboardVersion: (ws, id, note) =>
      request<DashboardVersionInfo>(`${dashPath(ws, id)}/versions`, {
        method: "POST",
        body: JSON.stringify({ note }),
      }),
    restoreDashboardVersion: (ws, id, n) =>
      request<DashboardRecord>(`${dashPath(ws, id)}/versions/${n}/restore`, { method: "POST" }),
    dashboardData: (ws, id, pageId, filters) =>
      request(`${dashPath(ws, id)}/data`, {
        method: "POST",
        body: JSON.stringify({ page_id: pageId, filters }),
      }),
    filterOptions: (ws, id, widgetId) =>
      request(`${dashPath(ws, id)}/filters/${encodeURIComponent(widgetId)}/options`, {
        method: "POST",
      }),
    checkPublish: (ws, id, body) =>
      request<PublishCheck>(`${dashPath(ws, id)}/publish/check`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    publish: (ws, id, body) =>
      request<PublicationInfo>(`${dashPath(ws, id)}/publish`, {
        method: "POST",
        body: JSON.stringify(body),
      }),
    getPublication: async (ws, id) => {
      try {
        return await request<PublicationInfo>(`${dashPath(ws, id)}/publication`);
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
    },
    setPublicationChat: (ws, id, body) =>
      request<PublicationInfo>(`${dashPath(ws, id)}/publication/chat`, {
        method: "PATCH",
        body: JSON.stringify(body),
      }),
    unpublish: async (ws, id) => {
      await request(`${dashPath(ws, id)}/publication`, { method: "DELETE" });
    },
    runQuery: (ws, body) =>
      request<QueryResult>(`${wsPath(ws)}/query`, { method: "POST", body: JSON.stringify(body) }),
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
