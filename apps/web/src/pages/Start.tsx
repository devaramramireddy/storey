import { Navigate } from "react-router";

import { useMe } from "../queries";
import { ErrorScreen, Loading } from "./ui";

/** Sends a signed-in user to their first workspace, or to create one. */
export default function Start() {
  const me = useMe();
  if (me.isPending) return <Loading />;
  if (me.isError) return <ErrorScreen error={me.error} />;
  const first = me.data.workspaces[0];
  return <Navigate to={first ? `/w/${first.id}` : "/workspaces/new"} replace />;
}
