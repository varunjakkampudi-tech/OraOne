# Licensing audit

This is a source audit, not legal advice.

Updated December 2026: the repository is intentionally public. The root
`LICENSE` is proprietary and all-rights-reserved, worded for a public
repository: the source is visible for viewing and evaluation only, and public
access grants no license to use, copy, modify or distribute it. The license
holder name is unchanged; confirming the legal entity behind it is still an
owner/legal task. The widget-package rows below are stale — that package path
no longer exists in this checkout — and are kept only as a record of the
earlier finding.

| Surface         | Evidence                                                | Current interpretation                                                                                     | Action                                                                                        |
| --------------- | ------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| Root repository | LICENSE                                                 | Proprietary, all rights reserved, with an OraOne Technologies Pvt. Ltd. copyright line and contact address | Confirm legal owner/entity and contact; wording updated for public visibility (December 2026) |
| Widget package  | frontend/packages/oraone-widget/package.json            | Declares MIT while the root repository is proprietary                                                      | Stale: path no longer exists in this checkout; verify before relying on this row              |
| Widget README   | frontend/packages/oraone-widget/README.md               | Repeats MIT attribution                                                                                    | Stale: path no longer exists in this checkout                                                 |
| Dependencies    | frontend/package-lock.json and backend/requirements.txt | Declared, but no generated SBOM or full license report in this checkout                                    | Generate a dependency license/SBOM report before release                                      |

The root LICENSE wording was updated in December 2026 for a public, all-rights-reserved repository (holder unchanged). That does not settle ownership or entity registration.
