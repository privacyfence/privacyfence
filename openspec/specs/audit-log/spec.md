# audit-log Specification

## Purpose
The audit log is PrivacyFence's append-only record of every gate decision and security-relevant event. It keeps one file per person and ISO week, protects each file with a keyed hash chain, exports each week to a spreadsheet, can be verified with a command-line script, can forward entries to a central collector on a best-effort basis, and records which AI system made each request and how far that identity can be trusted.

## Requirements

### Requirement: Weekly per-principal JSONL files
The system SHALL append each audit entry as one JSON line to a file named for the entry's ISO week (for example `2026-W28.jsonl`) inside the audit directory of the principal that made the request, creating the directory if it is missing.

#### Scenario: Entries of one week share a file
- **WHEN** two entries with the same week value are recorded
- **THEN** the week's `.jsonl` file contains two lines, one per entry

#### Scenario: Entries of different weeks are separated
- **WHEN** entries for two different weeks are recorded
- **THEN** each week has its own `.jsonl` file

### Requirement: Entry identity and provenance fields
The system SHALL stamp every recorded entry with the current schema version (9), a freshly generated `event_id` unique to that line, the install's deployment id and the fingerprint of the privacy policy in effect, while keeping any `event_id`, deployment id or policy fingerprint a caller set explicitly. The `request_id` MAY repeat across the pending and decided entries of one deferred approval; `event_id` never repeats.

#### Scenario: Two entries get distinct event ids
- **WHEN** two entries are recorded without an `event_id`
- **THEN** their stored `event_id` values are non-empty and different, and both carry `schema_version` 9

#### Scenario: Policy fingerprint changes apply to later entries only
- **WHEN** the policy fingerprint is changed after one entry is recorded and another entry is then recorded
- **THEN** the first entry keeps the old fingerprint and the second carries the new one

#### Scenario: Older lines still load
- **WHEN** a line without a `schema_version` key is read back
- **THEN** it is treated as schema version 1 with empty values for fields added later

### Requirement: Allowed-by attribution
The system SHALL record in `allowed_by` who allowed a call, and for lines with no stored value readers and the export SHALL infer it.

#### Scenario: Person allowed the call
- **WHEN** a call is allowed by an approval, an Always-allow acceptance or a temporary-accept acceptance
- **THEN** `allowed_by` is `person`

#### Scenario: Value derived from decision and rule source
- **WHEN** an `auto_accepted` decision matched an organization rule
- **THEN** `allowed_by` is `org_rule`, and a `rejected` decision gives an empty value

#### Scenario: Rule source of an auto-accept
- **WHEN** an auto-accept is matched by a person's rule, an organization rule or a scoped token's rule
- **THEN** `allowed_by` is `person_rule`, `org_rule` or `token_rule` respectively, and it is empty for every other decision

#### Scenario: Legacy line inferred
- **WHEN** an `auto_accepted` line without `allowed_by` has an agent id starting with `scoped-token:`
- **THEN** its effective allowed-by is `token_rule`

#### Scenario: Other legacy inferences
- **WHEN** a line without `allowed_by` carries the temporary-accept rule, is an automatic connector row, or is any other auto-accept carrying a rule
- **THEN** its effective allowed-by is `person`, `no_approval_needed` or `person_rule` respectively

### Requirement: Keyed hash chain
The system SHALL chain the entries of an audit directory with HMAC-SHA256 using a per-directory random key kept in a key file beside the logs, and SHALL persist the last hash so the chain continues across restarts.

#### Scenario: Entry hash fields
- **WHEN** an entry is recorded
- **THEN** it stores `prev_hash` (the previous entry's hash, or 64 zeros for the first entry of a chain) and `entry_hash` over all its other fields

#### Scenario: Key or state cannot be kept
- **WHEN** the key cannot be persisted or the chain state is missing or unreadable
- **THEN** recording continues, with a new key or a new chain segment starting from the zero hash

#### Scenario: First and second entries chain
- **WHEN** two entries are recorded in a fresh directory
- **THEN** the first has `prev_hash` of 64 zeros and the second has the first's `entry_hash` as its `prev_hash`

#### Scenario: Chain continues after restart
- **WHEN** a new logger is created over a directory that already holds entries and records another entry
- **THEN** the new entry's `prev_hash` is the last stored `entry_hash`

### Requirement: Chain verification
The system SHALL verify a week's file by recomputing each entry's hash and comparing each `prev_hash` with the previous entry's hash, and SHALL report the 1-based line of the first failure.

#### Scenario: Failures reported
- **WHEN** a file holds an altered entry, a reordered, inserted or removed entry, a malformed JSON line, an unchained line after a chained one, or a first chained line after unchained lines that does not start from the zero hash
- **THEN** verification reports the 1-based line of the first failure

#### Scenario: Accepted inputs
- **WHEN** a file has unchained lines before the first chained line, blank lines, or the week file is missing
- **THEN** the unchained lines are accepted, blank lines are skipped, and a missing file is reported as OK with zero entries checked

#### Scenario: Edited field breaks the chain
- **WHEN** any recorded field of a stored line is edited
- **THEN** verification of that week fails at that line

#### Scenario: Legacy lines then chain
- **WHEN** a file holds unchained legacy lines followed by chained lines starting from the zero hash
- **THEN** verification passes

### Requirement: Verification script exit codes
The system SHALL provide `scripts/verify_audit_log.py`, taking an audit directory and optional repeatable `--week YYYY-WNN`, that prints one OK or FAILED line per week and exits 0 only when every checked chain is intact.

#### Scenario: Weeks checked
- **WHEN** the script runs with `--week` values, or without any
- **THEN** it checks the named weeks, or every `.jsonl` file, and prints one OK or FAILED line per week

#### Scenario: Intact chains
- **WHEN** every checked chain is intact
- **THEN** the exit code is 0

#### Scenario: Failed check
- **WHEN** any check fails
- **THEN** the exit code is 1

#### Scenario: Cross-week checks without --week
- **WHEN** the script runs without `--week` and a week's first entry does not continue the previous week's last entry (a removed or replaced week), or the newest week's last entry differs from the persisted chain state
- **THEN** it fails

#### Scenario: Week starting from the zero hash
- **WHEN** a week starts from the zero hash
- **THEN** it is reported as a note, not a failure

#### Scenario: Usage errors
- **WHEN** the directory does not exist, or exists without a chain key
- **THEN** the exit code is 2

#### Scenario: Nothing to verify
- **WHEN** the directory has a key but no `.jsonl` files
- **THEN** the exit code is 1

#### Scenario: Removed middle week
- **WHEN** a middle week's file is deleted from a three-week set and the script runs without `--week`
- **THEN** the exit code is 1

### Requirement: Weekly spreadsheet export
The system SHALL export a week's entries to an `.xlsx` workbook with a Decisions sheet (one row per entry, an Allowed By column and per-decision row colours, with organization-rule rows in their own colour) and a Summary sheet of counts, skipping malformed lines, and SHALL at startup export every week that has a `.jsonl` file but no `.xlsx` yet. Text cells starting with `=`, `+`, `-`, `@`, a tab or a carriage return SHALL be prefixed with an apostrophe so they cannot act as formulas.

#### Scenario: Only missing weeks exported
- **WHEN** pending exports run and one of two weeks already has an `.xlsx`
- **THEN** only the other week gets a new workbook

#### Scenario: Formula neutralised
- **WHEN** an entry's batch id or summary starts with `=`
- **THEN** the cell value starts with an apostrophe

### Requirement: Security-event decision values
The system SHALL record security-relevant events as entries whose `decision` is a fixed name.

#### Scenario: Denial decisions
- **WHEN** a call is denied without prompting
- **THEN** the decision is `denied_unattended` or `denied_scoped_token`

#### Scenario: WebAuthn and step-up events
- **WHEN** a WebAuthn or step-up event occurs
- **THEN** the decision is one of `webauthn_credential_enrolled`, `webauthn_credential_removed`, `webauthn_enrollment_refused`, `webauthn_recovery_code_used`, `webauthn_recovery_refused`, `step_up_requirement_enabled` or `step_up_requirement_disabled`

#### Scenario: Scoped-token proposal events
- **WHEN** a scoped-token proposal changes state
- **THEN** the decision is one of `scoped_token_proposed`, `scoped_token_proposal_accepted`, `scoped_token_proposal_declined` or `scoped_token_proposal_expired`

#### Scenario: Runtime credential and organization rule events
- **WHEN** a runtime credential or organization rule event occurs
- **THEN** the decision is one of the `runtime_credential_*` events, `org_rule_added`, `org_rule_removed` or `org_rule_verbs_changed`

#### Scenario: Scoped-token denial recorded
- **WHEN** a scoped token's call is refused without prompting
- **THEN** the entry's decision is `denied_scoped_token`

### Requirement: Only releases count as prior approvals
The system SHALL count only entries whose decision releases data as prior approvals of the same request in a week.

#### Scenario: Prior approvals counted
- **WHEN** a request has one `approved`, one `auto_accepted` and one `rejected` entry in the week
- **THEN** the recent-match count for it is 2

#### Scenario: Release decisions
- **WHEN** prior approvals are counted
- **THEN** only `approved`, `auto_accepted`, `accepted_via_accept_all` and `accepted_via_temp_session` count as releases of data

### Requirement: Best-effort forwarding
The system SHALL, when forwarding is enabled, submit each recorded entry to a bounded background queue after the local write, and a full queue, a send failure or a slow collector MUST NOT block, delay or lose the local record.

#### Scenario: Full queue drops one entry
- **WHEN** the forwarding queue is full and another entry is submitted
- **THEN** no exception is raised and a warning is logged

#### Scenario: All principals share forwarding
- **WHEN** a second person's logger is built after forwarding was configured
- **THEN** that person's entries are forwarded too

### Requirement: Forwarding transports and configuration
The system SHALL forward entries by syslog or HTTP as configured and SHALL reject an invalid forwarding configuration.

#### Scenario: Syslog message
- **WHEN** an entry is forwarded by syslog
- **THEN** it is sent as an RFC 5424 message, with the message id taken from the decision (stripped of unsafe characters) or a dash, over UDP or over TCP with octet-counting framing

#### Scenario: HTTP delivery
- **WHEN** an entry is forwarded by HTTP
- **THEN** one JSON object per entry is POSTed, a bearer token read at send time from a configured environment variable is added when set, and a status of 300 or above is treated as a failure

#### Scenario: Non-https URL refused
- **WHEN** an HTTP sender is built for a URL that does not start with https
- **THEN** building it fails with an error

#### Scenario: Invalid configuration
- **WHEN** a configuration is missing its required host or URL, or has an unknown kind
- **THEN** it is rejected

### Requirement: Agent identification
The system SHALL stamp each entry that has no explicit agent fields with the request's agent id, name, version and source, treating only the sources `override` and `oauth_client` as attested.

#### Scenario: Claims are not attestations
- **WHEN** an agent's source is `client_info` or `endpoint`
- **THEN** it is the caller's own claim and MUST NOT be upgraded to an attestation

#### Scenario: Source never upgraded
- **WHEN** a known client name arrives with source `client_info`
- **THEN** the identity is the known system's name with source `client_info`, which is not attested

#### Scenario: Vendor registration
- **WHEN** a registration's redirect URIs are checked
- **THEN** it is attested as a vendor only when every redirect URI matches that vendor's own callback patterns

#### Scenario: No signal
- **WHEN** a request has no usable name or source
- **THEN** the entry's agent fields are all empty, never a default brand

### Requirement: Agent name matching and sanitising
The system SHALL match a claimed agent name to a known AI system only by exact equality and SHALL sanitize caller-supplied strings.

#### Scenario: Exact match only
- **WHEN** a client name merely contains the name of a known system
- **THEN** it is recorded as an unknown id with the sanitized claimed name

#### Scenario: Equality rules
- **WHEN** a claimed name is compared with a known system
- **THEN** it matches only by exact, case-insensitive equality (or a fixed prefix and suffix around a non-empty server name), never by prefix or substring, otherwise the id is `unknown:` followed by the sanitized name

#### Scenario: Sanitised strings
- **WHEN** a caller supplies a string
- **THEN** it is stripped of control, bidirectional and other format characters, trimmed and cut to 64 characters

### Requirement: Agent label tiers
The system SHALL show an agent to people in one of three tiers: attested (a known system named by an attested source, or a scoped token's own agent shown by its token name), claimed (a known system named by a claimed source, shown as "Says it is <name>" and marked "Not verified"), or unknown ("Unrecognised AI system", followed by the sanitized claim when one was sent). Only the attested tier SHALL show a vendor brand mark.

#### Scenario: Claimed brand has no mark
- **WHEN** a known system is named through a claimed source
- **THEN** the label reads "Says it is <name>" with no brand mark and the card's subject is "the AI system"

#### Scenario: Attested source naming an unknown id
- **WHEN** an attested source names an id the registry does not know
- **THEN** the label is the unknown tier
