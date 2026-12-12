# Draft Terms, Privacy Notice, and Cookie Policy — local ETL dashboard

**Draft for review by a qualified Philippine privacy professional; not legal advice.** This document describes this repository's *local* implementation, not the hosted VistaBalayan application. Confirm the organization/controller name, contact details, lawful basis, retention periods, data-sharing arrangements, and intended deployment before use with real personal data or publication.

## Terms of local use

The pipeline and dashboard are provided for an authorized project operator's local analysis of tourism reports. The operator is responsible for permission to read the source and for protecting generated CSVs, SQLite databases, logs, and backups. Do not expose the unauthenticated localhost dashboard to a network, treat fixture metrics as live municipal figures, or use it as a substitute for verified official reporting. Software and data are provided without a promise of availability or fitness for official decisions; review and reconcile results against approved sources. Repository license/ownership and warranty terms require confirmation by the owner; this draft does not grant rights in third-party records.

## Privacy notice (Philippine Data Privacy Act of 2012 context)

- **Data flow:** An operator's read-only Supabase/PostgREST source request retrieves establishments, visitor reports, accommodation reports, and room-occupancy details. Raw CSVs, staging SQLite, transformed files including quarantine of invalid records, reporting SQLite, and execution logs are written locally. Raw and quarantine artifacts may contain fields beyond what the dashboard displays, potentially including personal data; inspect actual source schemas and exports before processing.
- **Dashboard data:** It reads the *local* reporting SQLite file in read-only mode and renders aggregated visitor/occupancy statistics, establishment/report counts, month summaries, and last load metadata. The HTTP JSON endpoint `/api/summary` exposes those aggregates to a browser on the same machine. The server logs incoming requests to its local console through Python's HTTP handler. It does not authenticate users or upload dashboard data to third parties.
- **Credentials:** `.env` contains local source credentials and is Git-ignored. The dashboard does not read it. Do not share it or commit generated data. The source service itself may maintain its own logs and privacy practices; they are outside this local dashboard and require confirmation.
- **Purpose and basis:** Intended for authorized ETL quality checks and tourism reporting. **Controller, lawful basis, transparency notice, data-subject rights process, DPO/contact point, cross-border transfer status, and actual retention schedule require owner confirmation.** Do not treat this text as authorization to extract personal data.
- **Security and retention:** Bind dashboard to 127.0.0.1 only; restrict machine and filesystem access, keep secrets outside Git, and apply approved retention/backup procedures. The repository has a retention command/policy but does not enforce all operational backups, RBAC, encryption-at-rest, or a production retention schedule. Do not clear real audit records merely to reset a test run. If source personal data is involved, perform a privacy impact assessment and verify lawful processing, minimization, access controls, breach response, and deletion/rights procedures with the organization.

## Cookie and browser-storage policy

The local dashboard serves inline HTML/CSS and a read-only JSON endpoint. It does **not** set cookies, use local/session storage, include third-party scripts, perform analytics, or provide advertising. Therefore there are **no optional cookies to accept or reject**, and no cookie-consent banner is presented in this local build; adding an inert banner with misleading choices would not provide meaningful consent. If future hosting adds optional analytics or tracking, block them until consent, implement *Accept All*, *Reject Optional*, and *Manage Preferences*, persist and allow withdrawal of choices, and update this policy with exact cookies/providers/retention. Reassess the notice before enabling such services.

## Items requiring confirmation before public or production use

1. Controller/legal entity, DPO contact, lawful basis, data-subject notice and rights channels.
2. Actual source fields containing personal data, precise analytics/third-party services, cookie inventory, sharing and international transfer.
3. Retention period and physical/cloud location for each raw, quarantine, staging, reporting, log, and backup artifact.
4. Authentication, authorization, TLS, audit access, backups, incident response, and publicly deployed hosting architecture.
5. Licenses, source-record ownership, and legal approval of the Terms and this privacy/cookie draft.
