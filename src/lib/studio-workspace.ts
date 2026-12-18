import { useEffect, useSyncExternalStore } from "react";
import { messageOf } from "@/lib/api/client";
import { listProjects } from "@/lib/api/studio";

// ---------------------------------------------------------------------------
// Active workspace (project) shared by every /studio screen.
//
// Pages render <StudioFrame> around their content but call the workspace hook
// in the page component itself, so a React context inside the frame could not
// reach them. A tiny external store keeps one selection for the whole studio,
// persists it, and every screen reads the same workspace the switcher shows.
// ---------------------------------------------------------------------------

export type StudioWorkspaceState = {
  id: string | null;
  name: string;
  workspaces: { id: string; name: string }[];
  error: string;
  loaded: boolean;
};

const WORKSPACE_STORAGE_KEY = "oraone-studio-workspace";

/** Stored choice wins when it still exists; otherwise the first workspace. */
export function pickWorkspaceId(
  workspaces: { id: string }[],
  stored: string | null,
): string | null {
  if (stored && workspaces.some((w) => w.id === stored)) return stored;
  return workspaces[0]?.id ?? null;
}

let workspaceState: StudioWorkspaceState = {
  id: null,
  name: "",
  workspaces: [],
  error: "",
  loaded: false,
};
let workspaceLoadStarted = false;
const workspaceListeners = new Set<() => void>();

function setWorkspaceState(next: StudioWorkspaceState) {
  workspaceState = next;
  workspaceListeners.forEach((listener) => listener());
}

function loadWorkspaces(force = false) {
  if (workspaceLoadStarted && !force) return;
  workspaceLoadStarted = true;
  listProjects()
    .then(({ items }) => {
      const workspaces = items.map((p) => ({ id: p.id, name: p.name }));
      let stored: string | null;
      try {
        stored = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
      } catch {
        stored = null;
      }
      const id = pickWorkspaceId(workspaces, stored);
      setWorkspaceState({
        id,
        name: workspaces.find((w) => w.id === id)?.name ?? "",
        workspaces,
        error: "",
        loaded: true,
      });
    })
    .catch((err) => {
      workspaceLoadStarted = false;
      setWorkspaceState({
        id: null,
        name: "",
        workspaces: [],
        error: messageOf(err, "Couldn't load your workspace."),
        loaded: true,
      });
    });
}

export function selectStudioWorkspace(id: string) {
  const found = workspaceState.workspaces.find((w) => w.id === id);
  if (!found) return;
  try {
    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, id);
  } catch {
    // Selection still applies for this session when storage is unavailable.
  }
  setWorkspaceState({ ...workspaceState, id, name: found.name });
}

/** Refresh the shared list after creating a workspace elsewhere. */
export function refreshStudioWorkspaces(selectId?: string) {
  if (selectId) {
    try {
      window.localStorage.setItem(WORKSPACE_STORAGE_KEY, selectId);
    } catch {
      // See selectStudioWorkspace.
    }
  }
  loadWorkspaces(true);
}

export function useStudioWorkspace(): StudioWorkspaceState {
  const state = useSyncExternalStore(
    (onChange) => {
      workspaceListeners.add(onChange);
      return () => workspaceListeners.delete(onChange);
    },
    () => workspaceState,
    () => workspaceState,
  );
  useEffect(() => {
    loadWorkspaces();
  }, []);
  return state;
}

/** Platform roles the backend allows into the admin console. */
export function canOpenAdminConsole(platformRole: string | undefined): boolean {
  return platformRole === "super_admin" || platformRole === "admin";
}
