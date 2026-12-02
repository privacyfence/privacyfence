# mcp-endpoint Specification

## Purpose
The `/mcp` Streamable HTTP endpoint is the only way an AI client reaches PrivacyFence. It lists connector tools and the `privacyfence_*` meta-tools for the signed-in person, forwards calls through the approval gates, and turns every failure into a tool error that never leaks third-party text.

## Requirements

### Requirement: The endpoint requires a valid bearer token
The system SHALL serve MCP over the `/mcp` path for GET, POST and DELETE and SHALL reject a request that carries no bearer token or an invalid one before any tool is listed or called.

#### Scenario: Missing token
- **WHEN** a client sends a request to `/mcp` without an `Authorization` bearer token
- **THEN** the response is an authentication failure and no MCP result is returned

#### Scenario: Valid token
- **WHEN** a client sends an `initialize` request with a token the server accepts
- **THEN** the request is served

### Requirement: Initialize result carries instructions and list-changed support
The system SHALL answer `initialize` with the server name `privacyfence`, a short set of instructions saying that PrivacyFence is a privacy and approval gateway, that an empty list or one with only `privacyfence_` tools means connectors are not set up yet, that `privacyfence_status` is the tool to call to find out, and that most conversations need no `privacyfence_*` tool, and SHALL advertise that the tool list can change.

#### Scenario: Instructions in initialize
- **WHEN** a client completes `initialize`
- **THEN** the result contains the instructions text mentioning `privacyfence_status`

#### Scenario: Live connector change
- **WHEN** the connector set changes while a client has an open session
- **THEN** that session is sent a `tools/list_changed` notification, and a failure to notify one session does not stop the others

### Requirement: Dead session ids do not lock a client out
The system SHALL strip the `Mcp-Session-Id` header from any non-2xx response, and SHALL open a fresh session for a POST `initialize` request (single or inside a batch) that names a session the server no longer holds, while any other request naming an unknown session still receives 404.

#### Scenario: Rejected opening request
- **WHEN** a request that does not open with `initialize` is refused with an error status
- **THEN** the response carries no `Mcp-Session-Id` header

#### Scenario: Initialize with a stale session id
- **WHEN** an `initialize` POST arrives with a session id the server no longer holds
- **THEN** it is handled as a new session and succeeds

#### Scenario: Other request with a stale id
- **WHEN** a non-`initialize` POST, a GET or a DELETE names an unknown session
- **THEN** the response is 404

### Requirement: Tool list shows the person's own connector tools and the meta-tools that apply
The system SHALL list, for the signed-in person, every tool of that person's currently built connectors followed by the meta-tools that apply to that person.

#### Scenario: Always-listed meta-tools
- **WHEN** a person lists tools
- **THEN** the meta-tools always include `privacyfence_check_policy`, `privacyfence_list_policy`, `privacyfence_propose_policy_change`, `privacyfence_begin_unattended_session`, `privacyfence_end_unattended_session`, `privacyfence_await_approval`, `privacyfence_status` and `privacyfence_create_upload_slot`

#### Scenario: Token proposal meta-tool listed
- **WHEN** the administrator has enabled scoped tokens and AI token proposals
- **THEN** `privacyfence_propose_scoped_token` is included, and only in that case

#### Scenario: Runtime credential status listed
- **WHEN** scoped tokens and AI token proposals are enabled, delivery of tokens into n8n is available and the caller does not use a scoped token
- **THEN** `privacyfence_runtime_credential_status` is included, and only in that case

#### Scenario: Install with no connectors
- **WHEN** a person with no authenticated connector lists tools
- **THEN** the list holds only meta-tools, including `privacyfence_status`

#### Scenario: Token proposals off
- **WHEN** AI token proposals are not enabled
- **THEN** `privacyfence_propose_scoped_token` and `privacyfence_runtime_credential_status` are not listed

#### Scenario: Another person's connectors
- **WHEN** two people are signed in to an organization server
- **THEN** each one's tool list reflects only that person's own connectors

### Requirement: Scoped tokens see a restricted tool list
The system SHALL restrict the tool list of a scoped token to the connector tools named in the token plus a fixed set of meta-tools, and SHALL refuse a call to any other tool and record the refusal in the audit log.

#### Scenario: Scoped tool list contents
- **WHEN** a scoped token lists tools
- **THEN** the list holds only the connector tools named in the token plus `privacyfence_status`, `privacyfence_check_policy`, `privacyfence_create_upload_slot`, `privacyfence_begin_unattended_session` and `privacyfence_end_unattended_session`

#### Scenario: Tool outside the token
- **WHEN** a scoped token calls a connector tool it does not name
- **THEN** the call returns an error result "Request denied: this token may not call <tool>." and an audit entry is written

#### Scenario: Revoked token
- **WHEN** a revoked scoped token lists tools or calls one
- **THEN** the list is empty and a call is refused with "Request denied: this token is no longer valid." and the refusal is audited

#### Scenario: Scoped status
- **WHEN** a scoped token calls `privacyfence_status`
- **THEN** the result adds a `token` object with the label, expiry, days left, whether it is expiring soon and the counts of rules and tools

### Requirement: Tool annotations are truthful
The system SHALL annotate every connector tool as read-only and idempotent when the tool only reads, as non-read-only, non-idempotent and destructive only when the tool deletes something, and otherwise as non-read-only, non-destructive and non-idempotent, and SHALL NOT offer any mode that annotates tools differently.

#### Scenario: Read tool
- **WHEN** a read-only tool is listed
- **THEN** its annotations say read-only true, destructive false, idempotent true

#### Scenario: Destructive tool
- **WHEN** a tool that deletes data is listed
- **THEN** its annotations say read-only false and destructive true

### Requirement: Tool input schemas come from the tool definition
The system SHALL present each connector tool's parameters as a JSON Schema object whose properties map integers, numbers and booleans to their JSON types and everything else to strings, lists only required parameters under `required`, and carries an optional parameter's non-null default, and SHALL pass an upstream tool's own schema through unchanged.

#### Scenario: Optional parameter with default
- **WHEN** a tool has an optional parameter with a default value
- **THEN** the schema property carries that default and the parameter is not in `required`

### Requirement: Calls return results or tool errors
The system SHALL return a connector or meta-tool result as text and, when the result is a JSON object, also as structured content; SHALL drop the `reason` argument and any argument the tool does not declare before the call reaches the connector; and SHALL return a tool error (not a transport error) naming the missing arguments when a required one is absent or "Unknown tool" when the name matches no tool.

#### Scenario: Object result
- **WHEN** a tool returns a JSON object
- **THEN** the call result has a text block and the same object as structured content

#### Scenario: Missing argument
- **WHEN** a call omits a required argument
- **THEN** the result is an error saying "Missing required argument" and listing what the tool needs

#### Scenario: Removed parameter
- **WHEN** a call includes an argument the tool no longer declares
- **THEN** that argument is ignored and the call proceeds

### Requirement: Repeated identical calls are deduplicated within a session
The system SHALL return the in-flight or just-finished result, for 30 seconds, when the same person, scoped token, session and AI client repeat an identical call, SHALL NOT reuse a read result recorded before a later write to the same connector, SHALL NOT reuse a failed call or a pending-approval answer, and SHALL never share a result across sessions or people.

#### Scenario: Retry of a read
- **WHEN** a client resends an identical read call within 30 seconds in the same session
- **THEN** the second call receives the first call's result without a second connector call

#### Scenario: Read after a write
- **WHEN** a write to the same connector finishes after the earlier read was cached
- **THEN** the repeated read is executed again

### Requirement: Failures are sanitised before reaching the client
The system SHALL return to the client, for any exception, only a fixed message ("Tool call failed. See the PrivacyFence log for details.") unless the exception is a value, lookup or type error or a named denial type written by PrivacyFence itself, in which case its message is returned with token-shaped substrings replaced by "[REDACTED]"; a bare runtime error from a connector SHALL always get the fixed message.

#### Scenario: Connector failure
- **WHEN** a connector raises a plain runtime error whose text contains a token
- **THEN** the client sees only the fixed generic message

#### Scenario: Denial message
- **WHEN** a gate denial is raised
- **THEN** its own text is returned, after redaction of secrets

### Requirement: Cursors are bound to the call that issued them
The system SHALL encode a paging cursor as unpadded URL-safe text of at most 4096 characters that records its operation and a digest of the call's parameters, and SHALL refuse a cursor that is malformed, over-long or not a string with "cursor is not valid", and a cursor issued for another operation or other parameters with "cursor belongs to a different call".

#### Scenario: Cursor from another query
- **WHEN** a cursor issued for one set of parameters is passed with different parameters
- **THEN** it is refused with "cursor belongs to a different call"

#### Scenario: Garbage cursor
- **WHEN** a cursor is not valid base64 or does not decode to the expected structure
- **THEN** it is refused with "cursor is not valid"

### Requirement: privacyfence_status reports setup state
The system SHALL answer `privacyfence_status` with the mode (always "org"), whether setup is complete (true when at least one connector is authenticated), one row per connector with its name, enabled and authenticated flags and blocked-by reason, a next step and a message, and SHALL write an audit entry; when nothing is authenticated the next step is "contact_your_administrator" and the sign-in link is null.

#### Scenario: Nothing authenticated
- **WHEN** no connector is authenticated
- **THEN** `setup_complete` is false, `next_step` is "contact_your_administrator", `sign_in_url` is null and the message tells the person to ask their administrator

#### Scenario: One connector authenticated
- **WHEN** at least one connector is authenticated
- **THEN** `setup_complete` is true and `next_step` is null

### Requirement: privacyfence_check_policy predicts a call without side effects
The system SHALL answer `privacyfence_check_policy` for a named connector and tool with a prediction of how the call would be gated, writing only an audit entry and causing no other side effect.

#### Scenario: Prediction fields
- **WHEN** a client asks about an existing connector and tool
- **THEN** the answer carries the gate, a verdict of auto_accept or requires_review (or unknown), the matched rule, its id and its source, a reason, whether the PII gate may apply, a pii_gate value with detail, and suggested rules for an uncovered call

#### Scenario: PII gate values
- **WHEN** the answer reports pii_gate
- **THEN** the value is one of "none", "allowed_by_token", "allowed_unless_inline" or "applies"

#### Scenario: Auto gate tool
- **WHEN** the tool's gate is auto (an unconditionally auto-accepted tool)
- **THEN** the verdict is auto_accept, the matched rule is null, pii_gate is "none" and suggested rules are empty

#### Scenario: Unknown connector
- **WHEN** the connector name is not known
- **THEN** the call returns an error "Unknown connector"

#### Scenario: Unknown tool
- **WHEN** the tool name is not known
- **THEN** the call returns an error "Unknown tool"

#### Scenario: Scoped token outside its tools
- **WHEN** a scoped token asks about a tool it does not name
- **THEN** the call is refused and audited

### Requirement: Unattended session meta-tools
The system SHALL, on `privacyfence_begin_unattended_session`, mark only the caller's own MCP session unattended and audit it when the administrator has enabled unattended sessions, and SHALL clear the mark on `privacyfence_end_unattended_session` or when the session ends.

#### Scenario: Feature enabled
- **WHEN** unattended sessions are enabled and a client calls `privacyfence_begin_unattended_session`
- **THEN** only that caller's own MCP session is marked unattended and the action is audited

#### Scenario: Feature disabled
- **WHEN** unattended sessions are not enabled and a client calls `privacyfence_begin_unattended_session`
- **THEN** the result is an error saying unattended sessions are disabled

#### Scenario: No session id
- **WHEN** the request carries no MCP session id
- **THEN** the call fails

#### Scenario: Explicit end
- **WHEN** a client calls `privacyfence_end_unattended_session`
- **THEN** the unattended mark is cleared

#### Scenario: Scoped token without opt-in
- **WHEN** a scoped token calls either tool
- **THEN** the answer carries an unattended flag and the administrator opt-in is not needed

#### Scenario: Session ends
- **WHEN** an unattended session's connection closes
- **THEN** its unattended mark is removed

### Requirement: Awaiting approvals returns status only
The system SHALL answer `privacyfence_await_approval` with a mapping from each given approval id to its status ("pending", "approved", "denied", "expired" or "unknown"), returning at the first change or at the timeout, with the timeout clamped to between 1 and 120 seconds, SHALL report ids belonging to another person as "unknown", and SHALL add the denier's feedback under a reserved key only for denied ids that have feedback.

#### Scenario: Timeout clamp
- **WHEN** a client asks for a timeout of 0 or of 100000 seconds
- **THEN** the wait lasts at least 1 second and at most 120 seconds

#### Scenario: Another person's approval
- **WHEN** an id belongs to a different person
- **THEN** its status is "unknown"
