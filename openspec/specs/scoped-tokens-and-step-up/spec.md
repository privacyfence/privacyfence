# scoped-tokens-and-step-up Specification

## Purpose
This capability covers two protections for unattended and high-risk use of PrivacyFence: scoped tokens, which are named, expiring credentials that give an AI client or automation its own tool list and its own auto-accept rules (with AI-proposed tokens and delivery into n8n), and WebAuthn passkey step-up, which requires a fresh passkey assertion from the person before a gated write, and optionally some reads, is approved.

## Requirements

### Requirement: Scoped token creation and secret handling
The system SHALL let a signed-in person create a scoped token only when the administrator has enabled tokens, and SHALL return its secret exactly once at creation and store only the secret's SHA-256 digest.

#### Scenario: Secret shown once
- **WHEN** a token is created
- **THEN** the secret is returned to the caller once and the stored record holds only its digest
- **AND** the secret starts with the prefix `pfst_`

#### Scenario: Creation limits
- **WHEN** a person creates a token
- **THEN** its name is 1 to 60 characters (letters, digits, spaces, dots, dashes or underscores, starting with a letter or digit) and unique among the person's tokens
- **AND** its lifetime is between 1 day and the configured maximum (default 90, never above 365)
- **AND** it has at least one tool or rule, only tools PrivacyFence offers, at most 50 rules, and the person has at most 50 tokens

#### Scenario: Validation errors
- **WHEN** a request uses a duplicate name, a lifetime above the maximum, no tool and no rule, or an unknown tool
- **THEN** creation is refused with a message and nothing is stored

#### Scenario: Not enabled
- **WHEN** scoped tokens are not enabled on the install
- **THEN** creation is refused with a message telling the person to ask the administrator

### Requirement: Token lookup, expiry and revocation
The system SHALL accept a presented secret only when it starts with `pfst_`, matches a stored digest and its token has not expired, and SHALL treat a revoked or missing token as a scope that allows nothing.

#### Scenario: Token file re-read
- **WHEN** a person's token file changed on disk
- **THEN** it is re-read so a revocation takes effect on the next call

#### Scenario: Revoked token fails closed
- **WHEN** a token is revoked and its secret is presented again
- **THEN** no token is found and a call that still carries it is refused for allowing nothing

#### Scenario: Missing record at call time
- **WHEN** a call carries a token whose record is missing at call time
- **THEN** it is treated as a scope that allows nothing and never falls back to the person's own access

#### Scenario: Rename
- **WHEN** a token is renamed to a unique name
- **THEN** its secret and rules are unchanged

#### Scenario: Extension
- **WHEN** a token is extended to a later expiry within the maximum lifetime
- **THEN** the extension is applied, which also revives an expired token

#### Scenario: Extension never shortens
- **WHEN** a token is extended to a date not later than its current expiry
- **THEN** the extension is refused

#### Scenario: Revoke all
- **WHEN** all of a person's tokens are revoked
- **THEN** each of them is removed

### Requirement: Fail-closed handling of a malformed token file
The system SHALL, when a person's token file cannot be read, treat that person as having no tokens, log a warning and report the token state as unknown, and SHALL skip a single malformed entry or unreadable rule without raising, so that the affected token or rule grants nothing. A token created before tokens held their own rules SHALL allow no rule-covered call until it is converted.

#### Scenario: Unreadable file
- **WHEN** the token file holds invalid JSON
- **THEN** no secret for that person is accepted and the token state is unknown

#### Scenario: One bad entry
- **WHEN** one entry of the file is malformed
- **THEN** the other tokens still load

### Requirement: Token tools and rules limit what a call can do
The system SHALL show a scoped token only its own tools (plus a fixed small set of PrivacyFence meta-tools) and SHALL refuse, with a `denied_scoped_token` audit entry naming the token, any call outside that list or made with a revoked token.

#### Scenario: Tool outside the token
- **WHEN** a token calls a tool not in its tool list
- **THEN** the call is refused and a `denied_scoped_token` entry is recorded

#### Scenario: Matching rule
- **WHEN** a token calls a permitted tool and one of the token's own rules matches
- **THEN** the call is auto-accepted

#### Scenario: No matching rule
- **WHEN** a token calls a listed tool and none of its rules covers the call
- **THEN** the call is denied immediately without prompting a person, without any approval card or pending approval

#### Scenario: Other rules do not count
- **WHEN** a token call is evaluated
- **THEN** neither the person's rules, the organization's rules nor the temporary-accept window count

#### Scenario: Policy change attempted
- **WHEN** a call made with a scoped token tries to change PrivacyFence's rules
- **THEN** it is refused and recorded as `denied_scoped_token`

#### Scenario: Other forbidden actions
- **WHEN** a scoped token tries to propose tokens or read token deliveries
- **THEN** it is not able to do so

#### Scenario: Attribution
- **WHEN** a call is made with a token
- **THEN** it is attributed to an attested agent named after the token

#### Scenario: Personal-data flags
- **WHEN** the token's personal-data flags allow it
- **THEN** personal data may be released in exports, downloads and reads
- **AND** otherwise the personal-data scan still applies

### Requirement: Rule sources for a new token
The system SHALL build a token's own rules from `new`, `copy` and `duplicate` requests, copying each exactly without following later changes, and SHALL refuse a request naming a rule that no longer exists or that is for tokens only.

#### Scenario: Request kinds
- **WHEN** a token is created with rule requests
- **THEN** `new` requests give a scope, value and verbs
- **AND** `copy` requests name one of the person's auto-accept rules or an organization rule (the person's winning an id collision)
- **AND** `duplicate` requests name a rule of one of the person's tokens

#### Scenario: Missing source rule
- **WHEN** a copy request names a rule that no longer exists
- **THEN** creation is refused with a message asking the person to reload

#### Scenario: Gated upstream tool
- **WHEN** a token lists a gated upstream tool
- **THEN** it needs either an administrator-attached approval for the server's current declaration or one of the token's own Always-allow rules

#### Scenario: Upstream approval by a non-admin
- **WHEN** a non-administrator sends an upstream tool approval
- **THEN** creation is refused

### Requirement: Token proposals by AI clients
The system SHALL let an AI client propose a scoped token only when the administrator has enabled proposals, and a proposal SHALL never mint a token by itself: only the person's confirmation creates it.

#### Scenario: Holding and review
- **WHEN** a proposal is made
- **THEN** it is held in memory for one hour, at most 5 pending per person, and is reviewable only in the proposing person's Settings

#### Scenario: Confirmed token limits
- **WHEN** a person confirms a proposal
- **THEN** the token may ask for no more than the proposal: only narrower rules, a subset of tools, no longer lifetime, no new personal-data permission and no upstream approvals

#### Scenario: Refused proposers
- **WHEN** a scoped token proposes, a proposal names upstream tools, or a proposal comes from an unattended session
- **THEN** it is refused

#### Scenario: Audit
- **WHEN** a proposal is made, accepted, declined or expires
- **THEN** each event is audited

#### Scenario: Proposal limit
- **WHEN** a person already has 5 pending proposals and another is added
- **THEN** it is refused with a message to review or decline them

#### Scenario: Widening refused
- **WHEN** the final request adds a tool or a longer lifetime than proposed
- **THEN** it is refused with the message that a proposed token can only be narrowed

#### Scenario: Expiry audited
- **WHEN** a proposal passes one hour
- **THEN** it is removed and a `scoped_token_proposal_expired` entry is recorded

### Requirement: Delivery of a token into n8n
The system SHALL, when a confirmed proposal asks for delivery into n8n, write a delivery record (state creating, never the secret) before the token or the n8n credential exists, then create the token and the n8n credential and mark the record delivered.

#### Scenario: Successful delivery
- **WHEN** the token and the n8n credential are created
- **THEN** the record is marked delivered and `runtime_credential_delivered` is audited

#### Scenario: Record before token
- **WHEN** a delivery starts and the delivery record cannot be written
- **THEN** no token and no credential are created

#### Scenario: Credential creation fails
- **WHEN** n8n refuses to create the credential
- **THEN** the token is revoked, the record is marked abandoned and a failure entry is recorded

#### Scenario: Failure cleanup
- **WHEN** a delivery fails
- **THEN** the token is revoked, the credential is deleted where one was made, the record is marked abandoned and `runtime_credential_delivery_failed` is audited

#### Scenario: Status tool answers
- **WHEN** the caller asks for the status of its own proposal
- **THEN** the answer is `pending`, `delivered`, `expired` (credential kept, person can extend) or `not_delivered`
- **AND** it never returns a secret, token id or the runtime host

#### Scenario: Status of another caller's proposal
- **WHEN** a caller asks for the status of a proposal that is not its own
- **THEN** the status tool does not answer for it

#### Scenario: Expired token status
- **WHEN** the delivered token has expired
- **THEN** the status is `expired` with a message to extend the token

### Requirement: Cleanup sweeper for delivered credentials
The system SHALL run a periodic sweep (every 5 minutes, or on demand) that deletes the n8n credential of a delivered record once its token is revoked, and audits `runtime_credential_deleted`.

#### Scenario: Revoked token cleans up
- **WHEN** a delivered token has been revoked
- **THEN** the next sweep deletes its n8n credential and removes the record

#### Scenario: Expired token keeps credential
- **WHEN** a delivered token has expired but is not revoked
- **THEN** the sweep leaves the credential in place until the token is revoked or extended

#### Scenario: Crash-interrupted delivery
- **WHEN** a record was left in the creating state by a crash
- **THEN** the sweep abandons it, revokes the token and deletes the credential

#### Scenario: Failed credential deletion
- **WHEN** a credential deletion fails
- **THEN** `runtime_credential_delete_failed` is audited at most once a day per credential

#### Scenario: Runtime address changed
- **WHEN** a record's runtime address is no longer the configured one
- **THEN** its token is revoked and `runtime_credential_orphaned` is audited

#### Scenario: Isolation of failures
- **WHEN** one record fails during a sweep
- **THEN** the other records are still processed
- **AND** a token file that cannot be read does not cause deletion

### Requirement: Step-up scope configuration
The system SHALL read the step-up settings (`enabled`, `scope`, `rp_id`, `rp_name`, `require_passkey` and `batch`) from the organization configuration and SHALL refuse a scope or batch mode that is not one of the allowed values.

#### Scenario: Defaults
- **WHEN** the settings are not configured
- **THEN** step-up is disabled, the scope is `writes_and_pii_reads` and the batch mode is `single_assertion`
- **AND** a missing relying-party id is taken from the server address

#### Scenario: Allowed values
- **WHEN** the configuration is read
- **THEN** the scope must be `writes`, `writes_and_pii_reads` or `writes_and_reads`, and the batch mode `single_assertion` or `per_item`

#### Scenario: Invalid scope
- **WHEN** the configured scope is not one of the three allowed values
- **THEN** startup configuration fails with an error naming them

#### Scenario: Scope never narrowed
- **WHEN** a person chooses a scope narrower than the configured one
- **THEN** the configured scope stays in effect
- **AND** a person may widen their own scope in Settings

#### Scenario: Unreadable preference
- **WHEN** a person's scope preference cannot be read
- **THEN** the configured scope stays in force

#### Scenario: When a passkey is required
- **WHEN** a gated write is approved
- **THEN** a passkey is required
- **AND** for a read a passkey is required only when the scope is `writes_and_reads`, or `writes_and_pii_reads` and personal data was flagged
- **AND** a bare confirm dialog never needs one

#### Scenario: Unflagged read under default scope
- **WHEN** a gated read has no personal data flagged and the scope is the default
- **THEN** no passkey is required

### Requirement: Passkey step-up for approving gated writes
The system SHALL, when step-up is enabled, require a fresh WebAuthn assertion with user verification before approving a decision that the effective scope covers (the "accept" and "Always allow" results), and SHALL release nothing until verification succeeds.

#### Scenario: Challenge binding
- **WHEN** a challenge is issued
- **THEN** it is a server nonce bound to that approval, person and decision, valid for 2 minutes and single use

#### Scenario: Approval needs passkey
- **WHEN** a person approves a gated write with step-up enabled and sends no assertion
- **THEN** a challenge is returned and the write is not released

#### Scenario: Expired or failed
- **WHEN** the challenge has expired or verification fails
- **THEN** an expired challenge is answered with `step_up_expired` and a failed verification with an error

#### Scenario: Rule from a sensitive confirm
- **WHEN** a person creates a rule from a sensitive confirm and `require_passkey` is on
- **THEN** a passkey is needed

#### Scenario: Step-up disabled
- **WHEN** step-up is disabled
- **THEN** no check applies

#### Scenario: Deny needs no passkey
- **WHEN** a person denies a gated request with step-up enabled
- **THEN** the denial is applied without an assertion

#### Scenario: Challenge replay
- **WHEN** an assertion obtained for one decision is submitted for a different decision or reused after verification
- **THEN** it is rejected

### Requirement: Batch approvals under step-up
The system SHALL, for a batch of decisions where at least one known, batchable, approving item needs step-up, require one assertion bound to the whole submitted set (order-independent, deny items included), so the same assertion cannot authorize a larger set or a flipped item.

#### Scenario: One assertion for a set
- **WHEN** a batch of two approvals needs step-up and a valid assertion for exactly that set is sent
- **THEN** both are applied

#### Scenario: Per-item mode
- **WHEN** batch mode is `per_item` and the batch contains an approval needing step-up
- **THEN** the request is refused with status 400 and nothing is applied

#### Scenario: Nothing enrolled with passkey required
- **WHEN** nothing is enrolled and `require_passkey` is on
- **THEN** the batch is refused with a message naming the security page

#### Scenario: Nothing enrolled without passkey required
- **WHEN** nothing is enrolled and `require_passkey` is off
- **THEN** the organization server refuses the batch and asks the person to decide each item on its card

#### Scenario: Denials only
- **WHEN** a batch contains only denials
- **THEN** it never needs step-up

#### Scenario: Batch id in audit
- **WHEN** a client supplies a batch id
- **THEN** it is kept in the audit trail only when it names a challenge this server issued

#### Scenario: Altered set
- **WHEN** an assertion bound to items A and B is submitted for A, B and C
- **THEN** verification fails

### Requirement: Passkey storage, recovery code and enrollment audit
The system SHALL store each person's passkeys in a per-person file readable only by its owner, require user verification at both enrollment and assertion, and treat an unreadable file as no passkeys.

#### Scenario: Sign count
- **WHEN** a sign count fails to advance
- **THEN** it is logged and not rejected

#### Scenario: Recovery code properties
- **WHEN** a recovery code is issued
- **THEN** there is one per person, shown once at enrollment and stored only as a salted hash
- **AND** it is replaced when a new one is stored

#### Scenario: Recovery code use
- **WHEN** a recovery code is presented
- **THEN** it is usable once, with case and whitespace ignored
- **AND** a wrong, absent or spent code is refused without detail

#### Scenario: Recovery code is single use
- **WHEN** the correct recovery code is consumed twice
- **THEN** the first succeeds and the second is refused

#### Scenario: Requirement change audit
- **WHEN** the daemon starts and the effective requirement (`enabled` and `require_passkey`) differs from the previous start
- **THEN** a `step_up_requirement_enabled` or `step_up_requirement_disabled` audit entry is recorded
- **AND** after a disable a persistent notice is shown until the requirement is restored

#### Scenario: Requirement turned off between starts
- **WHEN** the daemon starts with the passkey requirement off after a start with it on
- **THEN** a `step_up_requirement_disabled` entry is recorded and a notice is shown

#### Scenario: Enrollment audit
- **WHEN** passkeys are enrolled or removed, an enrollment is refused, or a recovery code is used
- **THEN** each is audited

#### Scenario: Corrupt credentials file
- **WHEN** a person's passkey file is corrupt
- **THEN** it reads as no passkeys enrolled and no error reaches the browser
