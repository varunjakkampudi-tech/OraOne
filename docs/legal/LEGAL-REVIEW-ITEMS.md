# Items that need owner or counsel decisions

The legal pages are published (version 2026-12-21). These items remain open for owner or counsel review; they do not block the published pages.

## Owner decisions

1. Legal entity name, registered address and contact details for legal notices (both documents).
2. Terms version and privacy version identifiers to set on the server (`LEGAL_TERMS_VERSION`, `LEGAL_PRIVACY_VERSION`, `LEGAL_MARKETING_VERSION`).
3. Retention periods for every category of personal data, including call audio and transcripts, conversation history, uploaded files and backups.
4. Whether call audio is stored, or only transcripts, and for how long.
5. Whether paid billing will be enabled, and if so pricing, taxes and currency.
6. Service-level commitment (the application currently promises no uptime).
7. The data-request process (access, correction, export, deletion): who receives requests, identity checks, timelines. Self-service export (`GET /account/export`) and account deletion (`DELETE /account`) are built and tested (`backend/tests/test_account_export_delete.py`); the manual request process around them still needs owner/counsel decisions.
8. Minimum age for users.
9. Backup location, encryption and off-host copies.
10. Whether existing accounts must re-accept new terms when a version changes.
11. Whether the optional marketing choice covers email only, or also messages on connected channels (WhatsApp, Instagram, SMS).

## Counsel decisions

12. India: applicability of the Digital Personal Data Protection Act 2023 and the Rules; notice wording; consent wording; grievance officer; processor contracts; cross-border transfers.
13. Consumer-law limits on the warranty disclaimer and liability cap, for India and for each market the owner targets.
14. Governing law, venue and dispute process.
15. Whether the AI-output disclaimer is adequate for regulated sectors (health, legal, finance) the customers may serve.
16. Telecom rules for voice and SMS campaigns (TRAI and TCCCPR in India), and what the terms must require from customers.
17. The lawful basis for each processing purpose, and whether consent or legitimate interest applies to security logging.
18. Whether each AI and messaging provider's no-training and retention settings meet the commitments written in the policy.

## Facts verified in the code (for reviewers)

- Sign-in: one-time email code, five-minute expiry, single use, hashed storage.
- Signup: an account is created only after a correct code and the required acceptances (see `backend/app/services/auth_service.py`).
- Consent records: `signup_consents` table, one row per document per account, with version and UTC time.
- Providers named in the code: Resend (sign-in codes, SMTP fallback), OpenRouter (the only AI provider; reranking is heuristic/local only), Meta WhatsApp and Instagram, Telegram, Twilio, ElevenLabs, Google, Stripe (billing not enabled), PostgreSQL with pgvector, Redis.
- Hosting: the free beta is live at oraone.in; the hosting provider and location are kept out of this public repository and should be confirmed in the published policy.
- Contact email currently active: founder@oraone.in.
- Legal version identifiers default to `2026-12-21` in code (`LEGAL_TERMS_VERSION` / `LEGAL_PRIVACY_VERSION`); the owner must confirm the production values match the published pages.
- Not verified: each provider's real retention and training terms, the production hosting location, and the backup setup (schedule, passphrase, off-host copy and a production restore drill have no recorded evidence yet; see `docs/operations/BACKUP-RESTORE.md`).
