# Documentation map

| Need                           | Document                                                                                                                                                                                                          |
| ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Vision and mission (draft)     | [Vision and mission](VISION-AND-MISSION.md), awaiting owner review                                                                                                                                                |
| Decisions record               | [Decisions](DECISIONS.md): free beta, AI caps, licence, Turnstile                                                                                                                                                 |
| Product status and blockers    | [Product portfolio](PRODUCT-PORTFOLIO.md)                                                                                                                                                                         |
| Every product, plainly         | [Products guide](guides/PRODUCTS.md)                                                                                                                                                                              |
| Install locally                | [Quickstart](guides/QUICKSTART.md)                                                                                                                                                                                |
| Every setting, with defaults   | [Configuration reference](operations/CONFIGURATION.md). [docs/CONFIGURATION.md](CONFIGURATION.md) points here                                                                                                     |
| Understand the system          | [System overview](architecture/SYSTEM-OVERVIEW.md)                                                                                                                                                                |
| Architecture folder (index)    | [Architecture index](architecture/README.md): [SYSTEM](architecture/SYSTEM.md), [DATA](architecture/DATA.md), [DEPLOYMENT-DIAGRAM](architecture/DEPLOYMENT-DIAGRAM.md), [diagram.html](architecture/diagram.html) |
| UI design                      | [Design index](design/README.md)                                                                                                                                                                                  |
| Architecture and flow diagrams | [Diagrams](architecture/DIAGRAMS.md)                                                                                                                                                                              |
| Add OraOne to a website        | [Website widget](guides/WEBSITE-WIDGET.md)                                                                                                                                                                        |
| Change identity or roles       | [Authentication and RBAC](architecture/AUTHENTICATION-RBAC.md) and [RBAC](RBAC.md)                                                                                                                                |
| Test changes                   | [Testing](guides/TESTING.md)                                                                                                                                                                                      |
| Deploy with Compose (generic)  | [Deployment](operations/DEPLOYMENT.md)                                                                                                                                                                            |
| Deploy to the Hostinger server | [Hostinger deployment](HOSTINGER-DEPLOYMENT.md)                                                                                                                                                                   |
| Recover data                   | [Backup and restore](operations/BACKUP-RESTORE.md)                                                                                                                                                                |
| Release gate                   | [Release checklist](operations/RELEASE-CHECKLIST.md)                                                                                                                                                              |
| Security controls and risks    | [Security controls and accepted risks](operations/SECURITY.md)                                                                                                                                                    |
| Security model                 | [Security model](security/SECURITY-MODEL.md)                                                                                                                                                                      |
| Report a vulnerability         | [SECURITY.md](../SECURITY.md)                                                                                                                                                                                     |
| Planned work                   | [Roadmap](ROADMAP.md)                                                                                                                                                                                             |
| What changed                   | [Changelog](../CHANGELOG.md)                                                                                                                                                                                      |
| Public media provenance        | [Media review](operations/MEDIA-REVIEW.md)                                                                                                                                                                        |
| Known cleanup candidates       | [Cleanup inventory](operations/CLEANUP-INVENTORY.md) (list only; nothing deleted)                                                                                                                                 |
| Common problems and fixes      | [Runbook](operations/RUNBOOK.md)                                                                                                                                                                                  |
| Admin console and secrets      | [Admin and configuration guide](guides/ADMIN-CONFIG.md)                                                                                                                                                           |

## More documents

| Need | Document |
| --- | --- |
| Feature inventory (superseded for status) | [Feature matrix](matrices/FEATURE_MATRIX.md) — historical inventory; current status is in the [product portfolio](PRODUCT-PORTFOLIO.md) |
| Threat model | [Threat model](security/THREAT_MODEL.md) |
| Row-level security plan | [Row-level security](security/ROW-LEVEL-SECURITY.md) |
| Accepted risk exceptions | [Risk exceptions register](security/RISK_EXCEPTIONS.md) |
| AI and retrieval design | [AI and RAG](architecture/AI-RAG.md) |
| Events and background workers | [Events and workers](architecture/EVENTS-WORKERS.md) |
| Target architecture (vision, not current state) | [Complete plan](architecture/COMPLETE-PLAN.md) |
| Design system detail | [Interface design](design/DESIGN.md) and [design system reference](design/DESIGN_SYSTEM.md), under the [design index](design/README.md) |
| Environment setup pointer | [Environment configuration](guides/ENVIRONMENT.md) |
| Local problems and fixes | [Troubleshooting](guides/TROUBLESHOOTING.md) |
| Development commands | [Development](operations/DEVELOPMENT.md) |
| CI gate packs | [CI gates pack](operations/CI-GATES-PACK.md) and [CI journey pack](operations/CI-JOURNEY-PACK.md) |
| Legal drafts and review items | [Legal documents (drafts)](legal/README.md): [privacy draft](legal/PRIVACY-POLICY.DRAFT.md), [terms draft](legal/TERMS-OF-SERVICE.DRAFT.md), [legal review items](legal/LEGAL-REVIEW-ITEMS.md) |
| Image provenance and credits | [Image credits](IMAGE-CREDITS.md) |
| Licence review | [Licensing audit](LICENSING-AUDIT.md) |
| Market note (October 2026, historical) | [Market and roadmap](product/MARKET-AND-ROADMAP.md) |
| UI validation notes (historical) | [Validation](ui/VALIDATION.md) and [implementation roadmap](ui/roadmap.md) |
| Governance records (archived) | [Governance archive, 20 October 2026](governance/goals/2026-10-20/README.md) and [archived goal sets](governance/goals/archive/README.md) |

RBAC and security records remain authoritative for their named scope.

October 2026 audit and status records are archived under [archive/2026-10-stage-a](archive/2026-10-stage-a/README.md) and are superseded — do not treat their statuses, counts or blocker list as current. Phase 1/2 and Theme v3 (white / ink / indigo, selected 18 December 2026, superseding Ink & Amber) changes are recorded in the [CHANGELOG](../CHANGELOG.md). A static frontend preview is live at [oraone.in](https://oraone.in) (GitHub Pages) for review only: it has no production backend, no live customer accounts, and sign-up stays closed. It is not a production deployment. There is no production server yet; deployment documents describe the planned host and the release procedure. Keep historical local results dated and separate from new CI, deployment, and live-runtime evidence.
