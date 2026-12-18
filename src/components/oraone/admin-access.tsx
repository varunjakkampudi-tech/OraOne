import type { ReactNode } from "react";
import { AdminAccessContext, type AdminAccess } from "@/lib/admin-access";

export function AdminAccessProvider({
  access,
  children,
}: {
  access: AdminAccess;
  children: ReactNode;
}) {
  return <AdminAccessContext.Provider value={access}>{children}</AdminAccessContext.Provider>;
}
