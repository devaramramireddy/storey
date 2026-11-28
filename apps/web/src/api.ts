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

export interface Api {
  fetchMe(): Promise<Me>;
  fetchWorkspace(id: string): Promise<Workspace>;
  createWorkspace(name: string): Promise<Workspace>;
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
  };
}
