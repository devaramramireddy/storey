import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type {
  ClassifyBody,
  ConfirmBody,
  MeasureBody,
  RelationshipBody,
  Upload,
  UploadStatus,
} from "./api";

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

/** Upload polling: every 1.5 s, giving up after about 10 minutes. */
export const pollConfig = { intervalMs: 1500, maxPolls: 400 };
const SETTLED: UploadStatus[] = ["awaiting_confirmation", "ready", "failed"];

export function useDatasets(workspaceId: string, enabled = true) {
  const { api } = useSession();
  return useQuery({
    queryKey: ["datasets", workspaceId],
    queryFn: () => api.listDatasets(workspaceId),
    enabled,
  });
}

/** Polls until the upload settles; `timedOut` is set if it never does. */
export function useUpload(workspaceId: string, uploadId: string | null, until = SETTLED) {
  const { api } = useSession();
  const queryClient = useQueryClient();
  const queryKey = ["upload", workspaceId, uploadId];
  const result = useQuery({
    queryKey,
    queryFn: () => api.getUpload(workspaceId, uploadId ?? ""),
    enabled: uploadId !== null,
    refetchInterval: (query) => {
      const status = (query.state.data as Upload | undefined)?.status;
      if (status && until.includes(status)) return false;
      return query.state.dataUpdateCount >= pollConfig.maxPolls ? false : pollConfig.intervalMs;
    },
  });
  void result.dataUpdatedAt; // re-render on every poll, even when the data is unchanged
  const count = queryClient.getQueryState(queryKey)?.dataUpdateCount ?? 0;
  const status = result.data?.status;
  const timedOut = !!status && !until.includes(status) && count >= pollConfig.maxPolls;
  return { ...result, timedOut };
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

export function useDataset(workspaceId: string, datasetId: string) {
  const { api } = useSession();
  return useQuery({
    queryKey: ["dataset", workspaceId, datasetId],
    queryFn: () => api.getDataset(workspaceId, datasetId),
  });
}

export function useClassifyColumn(workspaceId: string, datasetId: string) {
  const { api } = useSession();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ column, body }: { column: string; body: ClassifyBody }) =>
      api.classifyColumn(workspaceId, datasetId, column, body),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: ["dataset", workspaceId, datasetId] }),
        queryClient.invalidateQueries({ queryKey: ["datasets", workspaceId] }),
      ]),
  });
}

export function useMarkReviewed(workspaceId: string, datasetId: string) {
  const { api } = useSession();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => api.markReviewed(workspaceId, datasetId),
    onSuccess: (detail) => {
      queryClient.setQueryData(["dataset", workspaceId, datasetId], detail);
      return queryClient.invalidateQueries({ queryKey: ["datasets", workspaceId] });
    },
  });
}

export function useModel(workspaceId: string, enabled = true) {
  const { api } = useSession();
  return useQuery({
    queryKey: ["model", workspaceId],
    queryFn: () => api.getModel(workspaceId),
    enabled,
  });
}

function useModelMutation<T>(workspaceId: string, fn: (vars: T) => Promise<unknown>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["model", workspaceId] }),
  });
}

export function useModelActions(workspaceId: string) {
  const { api } = useSession();
  return {
    createMeasure: useModelMutation(workspaceId, (b: MeasureBody) =>
      api.createMeasure(workspaceId, b),
    ),
    deleteMeasure: useModelMutation(workspaceId, (id: string) =>
      api.deleteMeasure(workspaceId, id),
    ),
    createCalculated: useModelMutation(
      workspaceId,
      (v: { datasetId: string; name: string; formula: string }) =>
        api.createCalculated(workspaceId, v.datasetId, { name: v.name, formula: v.formula }),
    ),
    deleteCalculated: useModelMutation(workspaceId, (v: { datasetId: string; id: string }) =>
      api.deleteCalculated(workspaceId, v.datasetId, v.id),
    ),
    createRelationship: useModelMutation(workspaceId, (b: RelationshipBody) =>
      api.createRelationship(workspaceId, b),
    ),
    deleteRelationship: useModelMutation(workspaceId, (id: string) =>
      api.deleteRelationship(workspaceId, id),
    ),
  };
}

export function useDashboards(workspaceId: string, enabled = true) {
  const { api } = useSession();
  return useQuery({
    queryKey: ["dashboards", workspaceId],
    queryFn: () => api.listDashboards(workspaceId),
    enabled,
  });
}
