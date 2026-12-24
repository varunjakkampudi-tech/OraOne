# Risk Exceptions Register

This register records approved security risk exceptions for OraOne.

## Policy

Only the repository owner may approve an exception. Autonomous agents and contributors cannot approve risk exceptions. Every approved exception must include an explicit owner approval record, an expiration date, and documented evidence.

| ID  | Finding | Severity | Owner approval | Expiry | Evidence |
| --- | ------- | -------- | -------------- | ------ | -------- |

## Pending owner approval (not yet approved exceptions)

These items are recorded so the exposure is visible. Per the policy
above they are **not** approved exceptions until the repository owner
records approval with an expiry; agents must not treat this section as
approval.

| ID         | Finding                                                                                                                                                             | Severity                                      | Owner approval                        | Expiry                                                                                  | Evidence                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------- | ------------------------------------- | --------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| RE-2026-01 | CVE-2026-137940 in Pillow 13.0.0, pulled in transitively by python-pptx; `pip-audit` reports no fix version. CI ignores only this CVE (`.github/workflows/ci.yml`). | Unknown (advisory severity not recorded here) | **Pending — owner decision required** | Review on every dependency update; remove the CI ignore as soon as a fixed Pillow ships | `pip-audit -r backend/requirements.txt` on 2026-12-24: 1 vulnerability (pillow 13.0.0, CVE-2026-137940, no fix versions listed). Pillow is never imported by backend code (`grep -rn "from PIL" backend/app/` is empty); exposure is limited to whatever python-pptx does with image parts inside uploaded presentations. The previously ignored CVE-2026-25990 no longer appears in the audit and its ignore was removed on 2026-12-24. |
