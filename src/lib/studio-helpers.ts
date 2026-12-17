import { useEffect, useState } from "react";
import { messageOf } from "@/lib/api/client";
import { listProjects } from "@/lib/api/studio";

// Timestamp formatting and the signed-in account's workspace lookup for /studio screens.

export const when = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—";

/**
 * The first workspace for the signed-in account (created at first sign-in).
 *
 * @deprecated Use `useStudioWorkspace` from components/oraone/studio instead:
 * it honours the workspace switcher selection shared by every Studio screen,
 * while this hook always returns the first workspace and can disagree with
 * what the user selected. Kept only until remaining callers migrate; no
 * Studio component should add new uses.
 */
export function useWorkspaceId() {
  const [state, setState] = useState<{ id: string | null; error: string; loaded: boolean }>({
    id: null,
    error: "",
    loaded: false,
  });
  useEffect(() => {
    let cancelled = false;
    listProjects()
      .then(({ items }) => {
        if (!cancelled) setState({ id: items[0]?.id ?? null, error: "", loaded: true });
      })
      .catch((err) => {
        if (!cancelled)
          setState({
            id: null,
            error: messageOf(err, "Couldn't load your workspace."),
            loaded: true,
          });
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return state;
}
