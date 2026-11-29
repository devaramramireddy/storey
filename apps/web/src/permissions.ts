import type { Workspace } from "./api";

export const canEdit = (ws: Workspace) => ws.role === "owner" || ws.role === "editor";
export const canReadData = (ws: Workspace) => canEdit(ws) || ws.role === "steward";
