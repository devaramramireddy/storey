import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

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
