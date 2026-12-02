# connector-framework Specification

## Purpose
Defines how PrivacyFence describes and hosts connectors independent of any one service: the tool description every connector exposes, how an organization server builds and evicts a connector set per person, how services are offered by an administrator and signed in by each person on the Connect page, how an organization's own OAuth app is supplied as a signed connector config, how privacyfence_status reports connector state, and how operator-declared upstream MCP servers are proxied behind the approval gates.

## Requirements

### Requirement: Tool description contract
The system SHALL describe every connector tool by a name, a description, its parameters or a complete input schema, a read_only flag (default false) and a destructive flag (default false), and SHALL use a supplied input schema verbatim in place of one built from parameters.

#### Scenario: Defaults when absent
- **WHEN** a stored tool description lacks the read_only and destructive fields
- **THEN** the tool is treated as neither read-only nor destructive

#### Scenario: Round trip
- **WHEN** a tool description with parameters and an input schema is serialised and read back
- **THEN** the name, description, parameters, flags and input schema are unchanged

### Requirement: Full tool catalog without any service set up
The system SHALL be able to list every tool of every shipped connector, followed by the privacyfence_* meta-tools, with no duplicate names and without any connector being signed in.

#### Scenario: Catalog order and uniqueness
- **WHEN** the catalog is generated
- **THEN** every connector tool and every meta-tool appears once and the meta-tools come last

### Requirement: Connector set per person, built lazily and bounded
The system SHALL, on an organization server, build each person's connector set on that person's first request, reuse it for later requests, keep different people's sets separate, and refuse to build for a further person when 200 people's sets are live and idle eviction makes no room.

#### Scenario: First request builds
- **WHEN** a person makes a request and has no live connector set
- **THEN** one set is built for that person and a second request reuses it without building again

#### Scenario: Capacity reached
- **WHEN** the number of live sets equals the limit and none is idle
- **THEN** a request from a new person fails with a message that the connector registry is at capacity, while a person already cached is still served

### Requirement: Idle eviction and explicit eviction
The system SHALL drop a person's connector set after 30 minutes without use, drop one person's set after that person completes a service sign-in or a Grist API key connection, and drop every person's set when an administrator changes which services are offered or where they point.

#### Scenario: Sign-in completes
- **WHEN** a person finishes connecting a service on the Connect page
- **THEN** that person's next call rebuilds the connector set and sees the new service

#### Scenario: Administrator change
- **WHEN** an administrator changes the offered services
- **THEN** every person's set is rebuilt on their next request

### Requirement: Per-person service sign-in on the Connect page
The system SHALL show each offered service as a row on /connect with a Connect link, or Reconnect and a Connected badge once signed in, and SHALL show a row as not set up by the organization when the service is not offered or has no app.

#### Scenario: Not signed in to the server
- **WHEN** a browser without a session opens /connect
- **THEN** it is redirected to /login with next set to /connect

#### Scenario: Result message
- **WHEN** the person returns from a provider
- **THEN** /connect shows "<Service> connected." on success, or "Could not connect <Service>" when the sign-in was declined or the service is not configured

### Requirement: Sign-in attempt validity
The system SHALL accept a provider callback only once, within 10 minutes of the start, in the same signed-in session that started it, and only while the organization's app for that service is unchanged.

#### Scenario: Expired or reused attempt
- **WHEN** a callback arrives with an unknown, already used or older-than-10-minutes state
- **THEN** the response is 400 "Invalid or expired sign-in attempt. Return to /connect and try again."

#### Scenario: Another person finishes it
- **WHEN** the callback is opened in a session of a different person
- **THEN** nothing is stored and the browser is sent to /connect with an error for that service

### Requirement: Which services use which sign-in flow
The system SHALL use a browser OAuth sign-in for Gmail, Drive, Calendar, Contacts, Tasks, Apps Script, Slack, Salesforce, Grist, Miro, Jira and Confluence, SHALL treat Jira and Confluence as one shared Atlassian sign-in, SHALL use a phone number, code and optional two-step password for Telegram, a device-code approval for Peek, and an API key form for Grist when the organization does not use OAuth for it.

#### Scenario: Jira and Confluence share a grant
- **WHEN** a person connects either Jira or Confluence
- **THEN** both are reported connected

#### Scenario: Grist with OAuth organization
- **WHEN** a person submits a Grist API key while the organization connects Grist with OAuth
- **THEN** the page shows "Your organization connects to Grist with OAuth. Use Connect."

#### Scenario: Unknown service
- **WHEN** /oauth/start/<service> is requested for a service that has no OAuth flow
- **THEN** the response is 404 "Unknown service."

### Requirement: Administrator offers services; signed connector configs supply own apps
The system SHALL accept an organization's own OAuth app for google, slack, salesforce, atlassian, miro or grist only as a signed text file of at most 8 KB whose fields are in the fixed order, whose Ed25519 signature verifies, and whose serial is higher than any accepted before for that provider.

#### Scenario: First upload
- **WHEN** the first connector config for the server is uploaded without confirming the signing key's fingerprint
- **THEN** it is refused as needing confirmation, nothing is stored and no key is pinned

#### Scenario: Key pinned
- **WHEN** a later file is signed with a different key than the pinned one
- **THEN** it is refused and nothing changes

#### Scenario: Replay
- **WHEN** a file's serial is equal to or lower than the highest accepted for its provider
- **THEN** it is refused, and removing a config does not lower that highest serial

#### Scenario: Tampered stored file
- **WHEN** the server starts and a stored config no longer verifies under the pinned key
- **THEN** the start is refused naming the provider and no secret value appears in the message

### Requirement: privacyfence_status connector states
The system SHALL report, for each connector, whether it is enabled and authenticated, with blocked_by set to no_org_config when the service was never configured, not_authenticated when the person never signed in or the sign-in expired, or a short reason otherwise.

#### Scenario: Not signed in
- **WHEN** a person has not connected a service and calls privacyfence_status
- **THEN** that connector shows authenticated false and blocked_by not_authenticated

#### Scenario: Declared upstream server
- **WHEN** an upstream server is declared and no tool list has been saved
- **THEN** its upstreams row shows state waiting_for_admin with an admin_hint, and once saved it shows ready with tools_exposed

### Requirement: Upstream MCP server declaration
The system SHALL read declared upstream MCP servers once at start from the file named by PRIVACYFENCE_UPSTREAM_MCP_FILE or the text in PRIVACYFENCE_UPSTREAM_MCP (not both), as version 2 with at most 8 servers, each with id, label, url, optional allowed_principal_types and optional oauth settings, and SHALL refuse to start on any invalid value with a message naming the path of the value but not quoting it.

#### Scenario: Version 1 file
- **WHEN** the declaration is a version 1 file
- **THEN** the start is refused saying only version 2 is read

#### Scenario: Invalid id
- **WHEN** an id is not a lowercase letter followed by 1 to 15 lowercase letters or digits, is repeated, or collides with a built-in connector name, docs or sheets
- **THEN** the start is refused with an error at upstreams[<i>].id

#### Scenario: Address rules
- **WHEN** a url is not https, or is http to a non-loopback host, or contains a user name or fragment
- **THEN** the start is refused with an error at upstreams[<i>].url

#### Scenario: Both sources or oversize
- **WHEN** both variables are set, or the text exceeds 256 KiB, or a key is repeated
- **THEN** the start is refused

### Requirement: Upstream tool naming and admission
The system SHALL expose each saved upstream tool as <id>_<tool>, add a required reason argument to each, cut the description shown to the client to 700 characters, and refuse a call from a principal type not in allowed_principal_types.

#### Scenario: Caller type not allowed
- **WHEN** a caller of a type outside allowed_principal_types calls an upstream tool
- **THEN** the call fails with "PrivacyFence does not allow this caller to use the <label> server."

#### Scenario: No connection
- **WHEN** a person who has not signed in to the server calls one of its tools
- **THEN** the call fails with "<label> is not connected. Connect <label> on the Connect page (/connect)."

### Requirement: Admin review of upstream tools: Refresh then Save
The system SHALL expose no upstream tool until an administrator has used Refresh tools and then Save, SHALL keep serving the previous saved list until Save, and SHALL mark a fetched tool as new, changed or unsupported.

#### Scenario: Server changes a tool
- **WHEN** the upstream server changes a tool's description or schema and no one saves
- **THEN** clients keep seeing the previous saved list

#### Scenario: Save without or after a changed refresh
- **WHEN** Save is used with no refreshed list, or another refresh happened since
- **THEN** the answer is 409 "Refresh the tool list first." or "The tool list changed since you refreshed it. Refresh again."

#### Scenario: Unsupported tool
- **WHEN** a tool has a name outside 1 to 48 letters, digits, underscores or hyphens, an exposed name over 64 characters, a non-object schema, a reason property, a schema over 32 KB or one using $ref, $defs or definitions, or the list exceeds 50 tools
- **THEN** it is marked unsupported with a reason and is never saved

### Requirement: Upstream gate ceilings and defaults
The system SHALL default a tool to the review gate when the server marks it read-only and not destructive and to popup otherwise, SHALL treat auto as a ceiling that never skips a card without a person's Always allow rule for that tool, and SHALL return a changed tool to its default gate.

#### Scenario: Annotation classification
- **WHEN** a tool is read-only and not destructive
- **THEN** its default is review with verb read; a non-destructive write defaults to popup with verb update; an absent destructive hint defaults to popup with verb delete

#### Scenario: Unknown gate or tool on Save gates
- **WHEN** a gate other than review, popup or auto is submitted, or a tool not in the saved list
- **THEN** the answer is 400 "Gate must be review, popup or auto." or "That tool is not in the saved list."

### Requirement: Upstream call forwarding, limits and audit
The system SHALL forward a review-gate call first and show the result for release, forward a popup-gate call only after approval, show the person argument names but not values, cut an upstream error text to 500 characters, refuse a result over 1,000,000 characters, and record one upstream_forwarded audit entry per forwarded call holding no argument value, token or server text.

#### Scenario: Result too large
- **WHEN** an upstream tool result exceeds the limit
- **THEN** the call fails with "The <label> result is larger than 1 MB; ask for less."

#### Scenario: Upstream error
- **WHEN** the server answers with an error
- **THEN** the call fails with "The <label> server returned an error:" followed by the cleaned text of at most 500 characters

#### Scenario: Unreachable
- **WHEN** the server cannot be reached
- **THEN** the call fails with "The <label> server could not be reached."
