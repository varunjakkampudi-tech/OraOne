# Licensing audit

This is a source audit, not legal advice.

Updated December 2026: the repository is intentionally public. The root
`LICENSE` is proprietary and all-rights-reserved, worded for a public
repository: the source is visible for viewing and evaluation only, and public
access grants no license to use, copy, modify or distribute it. The license
holder is named generically as "OraOne" only (decision of 18 December 2026, see
[DECISIONS](DECISIONS.md)); no company-entity name is claimed. Confirming the
legal entity behind it, if one is formed, remains an owner/legal task and would
be a deliberate LICENSE update. The widget-package rows below are stale — that package path
no longer exists in this checkout — and are kept only as a record of the
earlier finding.

| Surface         | Evidence                                                | Current interpretation                                                                          | Action                                                                                                 |
| --------------- | ------------------------------------------------------- | ----------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| Root repository | LICENSE                                                 | Proprietary, all rights reserved, holder named generically as OraOne, contact founder@oraone.in | Generic holder is the recorded decision (18 December 2026); update only if a legal entity is confirmed |
| Widget package  | frontend/packages/oraone-widget/package.json            | Declares MIT while the root repository is proprietary                                           | Stale: path no longer exists in this checkout; verify before relying on this row                       |
| Widget README   | frontend/packages/oraone-widget/README.md               | Repeats MIT attribution                                                                         | Stale: path no longer exists in this checkout                                                          |
| Dependencies    | frontend/package-lock.json and backend/requirements.txt | Declared, but no generated SBOM or full license report in this checkout                         | Generate a dependency license/SBOM report before release                                               |

The root LICENSE wording was updated in December 2026 for a public, all-rights-reserved repository, with the holder named generically as OraOne. That does not settle ownership or entity registration.
