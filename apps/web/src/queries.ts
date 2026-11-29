import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { ConfirmBody, Upload, UploadStatus } from "./api";

import { useSession } from "./session-context";

export function useMe() {
  const { api } = useSession();
  return useQuery({ queryKey: ["me"], queryFn: () => api.fetchMe() });
}

export function useWorkspace(id: string) {
  const { api } = useSession();
  return useQuery({ queryKey: ["workspace", id], queryFn: () => api.fetchWorkspace(id) });
}

export function useCreateWorkspace() {
  const { api } = useSession();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (name: string) => api.createWorkspace(name),
    onSuccess: (workspace) => {
      queryClient.setQueryData(["workspace", workspace.id], workspace);
      return queryClient.invalidateQueries({ queryKey: ["me"] });
    },
  });
}

export const POLL_MS = 1500;
const SETTLED: UploadStatus[] = ["awaiting_confirmation", "ready", "failed"];

export function useDatasets(workspaceId: string, enabled = true) {
  const { api } = useSession();
  return useQuery({
    queryKey: ["datasets", workspaceId],
    queryFn: () => api.listDatasets(workspaceId),
    enabled,
  });
}

/** Polls until the upload settles (waiting for confirmation, ready or failed). */
export function useUpload(workspaceId: string, uploadId: string | null, until = SETTLED) {
  const { api } = useSession();
  return useQuery({
    queryKey: ["upload", workspaceId, uploadId],
    queryFn: () => api.getUpload(workspaceId, uploadId ?? ""),
    enabled: uploadId !== null,
    refetchInterval: (query) => {
      const status = (query.state.data as Upload | undefined)?.status;
      return status && until.includes(status) ? false : POLL_MS;
    },
  });
}

export function useConfirmUpload(workspaceId: string, uploadId: string) {
  const { api } = useSession();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ConfirmBody) => api.confirmUpload(workspaceId, uploadId, body),
    onSuccess: (upload) => {
      queryClient.setQueryData(["upload", workspaceId, uploadId], upload);
    },
  });
}
