import { OraOneLogo } from "@/components/oraone/logo";

// Same markup as the workspace shell's Brand, imported from the dependency-free
// logo module so public pages do not pull the whole shell into their bundle.
export function Brand() {
  return (
    <span className="brand">
      <OraOneLogo />
    </span>
  );
}
