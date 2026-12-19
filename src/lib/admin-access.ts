import { createContext, useContext } from "react";

// How the admin gate let this render through. "verified" means getMe()
// returned a platform role of super_admin or admin for the signed-in
// account (the server still re-checks the role on every admin API call).
// "preview" is the local-development design preview: no sign-in, sample
// screens only, and live panels must not call the API or offer actions.
export type AdminAccess =
  { mode: "verified"; email: string; platformRole: string } | { mode: "preview" };

export const AdminAccessContext = createContext<AdminAccess>({ mode: "preview" });

export function useAdminAccess(): AdminAccess {
  return useContext(AdminAccessContext);
}
