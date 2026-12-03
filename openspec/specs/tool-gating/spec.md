# tool-gating Specification

## Purpose
Every connector tool belongs to one of three gates: auto (runs at once), review (a read whose result a person sees before it is released) or popup (a write a person approves before it happens). This capability describes how the gate is chosen, how auto-accept rules, the personal-data scan, the grace window, deferred approvals, scoped tokens and unattended sessions change the outcome, and what is always recorded.

## Requirements

### Requirement: A tool's gate is fixed in code
The system SHALL assign every tool exactly one gate of auto, review or popup from a table in the code, and SHALL NOT let any setting, rule or caller move a tool to a different gate; every tool whose gate is not auto SHALL declare a required `reason` parameter.

#### Scenario: Gate table
- **WHEN** the gate of `gmail_list_messages`, `gmail_get_message` and `gmail_create_draft` is looked up
- **THEN** they are auto, review and popup respectively

#### Scenario: Reason required
- **WHEN** the parameters of any review or popup tool are inspected
- **THEN** it has a `reason` parameter marked required

### Requirement: Auto-gated tools run without a card
The system SHALL run an auto-gated tool immediately without asking anyone, and SHALL still record the call in the audit log.

#### Scenario: Auto tool
- **WHEN** a client calls an auto-gated tool such as `drive_list_files`
- **THEN** the result is returned with no approval card and an audit entry exists

### Requirement: A matching rule releases a call without a card
The system SHALL release a review or popup call without a card when an auto-accept rule covers it, checking an unscoped call against the person's rules first, then the organization's rules, then the grace window, and SHALL record the decision as auto-accepted with the rule's id and whether it came from the person, the organization or a token.

#### Scenario: Person's rule matches
- **WHEN** a review-gated read is covered by one of the person's auto-accept rules and the content has no personal-data match
- **THEN** the data is returned without a card and the audit entry says auto-accepted with that rule's id and source "person"

#### Scenario: No rule matches
- **WHEN** no rule covers a review or popup call
- **THEN** a card is shown to the person and the call waits for a decision

#### Scenario: Rule evaluation fails
- **WHEN** evaluating the rules raises an error
- **THEN** it is logged and treated as no match, so the call goes to a card

### Requirement: Personal data in a read always forces a card
The system SHALL scan the content-only text of a review-gated read for personal data and, when something is found, SHALL show the card even if a rule covers the call, SHALL require a second explicit confirmation after Allow once or Always allow, and SHALL treat a declined confirmation as a denial of the whole request.

#### Scenario: Rule plus personal data
- **WHEN** an auto-accept rule covers a read but the scan finds personal data in the content
- **THEN** the call is not auto-accepted and a card with a second confirmation is shown

#### Scenario: Confirmation declined
- **WHEN** the person clicks Allow once and then declines the second confirmation
- **THEN** the call is denied and the audit entry says rejected

#### Scenario: Content already reviewed
- **WHEN** a read is of content PrivacyFence itself wrote and that is unchanged since
- **THEN** the match is still recorded in the audit entry but the second confirmation is not forced

### Requirement: Popup-gated writes are not scanned, except uploads
The system SHALL NOT force the personal-data confirmation on a popup-gated write, SHALL show only an informational flag when the drafted content looks like personal data, and SHALL apply the real scan, the forced confirmation and a denial on decline only to the content of `drive_upload_file` and `peek_upload_page`.

#### Scenario: Ordinary write with personal data in the draft
- **WHEN** a popup-gated write's content contains personal data
- **THEN** no second confirmation is required and the audit field for personal data stays false

#### Scenario: Upload with a match
- **WHEN** `drive_upload_file` content matches the personal-data scan
- **THEN** a matching rule does not auto-accept it and a second confirmation is required

### Requirement: Same-file grace window after Allow once
The system SHALL, when a person chooses Allow once on a popup call of an eligible repeated-edit operation that names its file, auto-accept further calls of the same operation on the same file for 300 seconds, in memory only.

#### Scenario: Eligible operations
- **WHEN** the operation is a repeated-edit one such as the sheet value, format and dimension insertion tools, or the document edit and format tools and similar
- **THEN** the window is offered and later calls are recorded as accepted via the temporary session

#### Scenario: Operations and callers without a window
- **WHEN** the operation is destructive or one-shot (such as deleting dimensions, adding or renaming a sheet, replacing a file's content, uploading, moving or copying a file), or the caller is a scoped token
- **THEN** the window is not offered

#### Scenario: Second edit within the window
- **WHEN** a person has allowed one `drive_sheets_write_range` call for a spreadsheet and the same tool is called for the same spreadsheet again within 300 seconds
- **THEN** it is auto-accepted without a card with the rule label "session_temp_accept" and no rule id

#### Scenario: Different file
- **WHEN** the same tool is called for a different spreadsheet
- **THEN** a card is shown

#### Scenario: After expiry or restart
- **WHEN** 300 seconds have passed or the server has restarted
- **THEN** the next call is shown on a card

### Requirement: Always allow offers rules scoped to the item
The system SHALL offer, on a review card, one Always allow button per standing rule that plausibly covers the item, and on a popup card at most the single rule that exists for that write, SHALL ask for a second confirmation naming the rule before saving it, SHALL save it so that other pending approvals it covers are released at once, and SHALL accept the call once without a rule if that confirmation is cancelled.

#### Scenario: Confirmed rule
- **WHEN** the person clicks an Always allow button and confirms the rule
- **THEN** the rule is stored, the data is returned and the audit entry says accepted via accept-all with the rule name

#### Scenario: Cancelled rule
- **WHEN** the person clicks Always allow and cancels the rule confirmation
- **THEN** the call is accepted once and no rule is stored

### Requirement: Slow decisions become pending approvals
The system SHALL wait for a person's decision for a short hold window (30 seconds by default) and then return a result with status "approval_pending", an approval id, a URL, an expiry time, the person's pending count, a binder URL and a message telling the client to relay the URL and call `privacyfence_await_approval`, SHALL keep the card open in the background, and SHALL release data only when the identical call is repeated after approval.

#### Scenario: Not decided in time
- **WHEN** nobody decides within the hold window
- **THEN** the client receives status "approval_pending" with an approval id and the audit entry says approval pending

#### Scenario: Re-issue after approval
- **WHEN** the person approves and the client repeats the identical call
- **THEN** the call returns the data without a second card

#### Scenario: Several waiting
- **WHEN** the person already has other approvals waiting
- **THEN** the hold window is skipped and the result's message points at the binder and tells the client to issue its other ready calls and wait for all ids together

### Requirement: Approval is bound to the whole request
The system SHALL bind a stored decision to the connector, the tool, every argument the agent sent and what the card showed, so that a changed argument of any tool produces a different binding and needs its own approval, and SHALL NOT let a client-claimed agent identity influence any gate outcome.

#### Scenario: Changed argument
- **WHEN** any single parameter of a review or popup tool differs between two calls
- **THEN** the two calls do not share a stored approval

### Requirement: Denials are final and explain themselves
The system SHALL, when a person denies a call, fail the call with an error that starts "Request denied by user.", carry the person's feedback when given, and record the decision as rejected.

#### Scenario: Plain deny
- **WHEN** the person clicks Deny
- **THEN** the call raises "Request denied by user." and the audit entry says rejected

### Requirement: Unattended sessions deny instead of asking
The system SHALL, in a session marked unattended, deny at once and without a card any review or popup call that no rule auto-accepts, SHALL record it as denied while unattended, and SHALL include the personal-data categories (never the matched text) in the refusal when the scan, not a missing rule, stopped the call; calls covered by a rule and not blocked by the scan run as usual.

#### Scenario: No rule
- **WHEN** an unattended session calls a popup tool no rule covers
- **THEN** the call fails with "Request denied: this connection is in an unattended session and no auto-accept rule matches this call, so it can't be approved without a human present." and no pending approval is created

#### Scenario: Rule with personal data
- **WHEN** an unattended session reads content a rule covers but the scan finds personal data
- **THEN** the call is denied with a message naming the categories found

### Requirement: Scoped-token calls are deny-only against the token's own rules
The system SHALL evaluate a call made with a scoped token against only that token's rules (never the person's, the organization's or the grace window), SHALL deny at once and without a card any call they do not cover, recording "denied_scoped_token", and SHALL let the token's personal-data allowances lift the scan only for the tools those allowances name and only when a token rule covers the call.

#### Scenario: Uncovered call
- **WHEN** a scoped token calls a review or popup tool none of its rules covers
- **THEN** the call fails with "Request denied: this call uses a scoped token, and none of the token's rules covers it." and no card is shown

#### Scenario: Personal data allowed by token
- **WHEN** a token that allows personal data in reads calls `gmail_get_message` with a covering rule and the content matches the scan
- **THEN** the call is auto-accepted with rule source "token" and the audit entry says personal data was detected

#### Scenario: Confluence attachment returned inside the result
- **WHEN** a token that allows personal data in reads, and not in exports, downloads a Confluence attachment that comes back inside the result, under a covering rule, and the content matches the scan
- **THEN** the call is auto-accepted with rule source "token" and the audit entry says personal data was detected

#### Scenario: Confluence attachment delivered as a link
- **WHEN** a token that allows personal data in exports and downloads downloads a Confluence attachment that is delivered as a one-time link, under a covering rule, and the content matches the scan
- **THEN** the call is auto-accepted with rule source "token"
- **AND** a token that allows personal data only in reads is denied with `denied_scoped_token`

#### Scenario: Delivery follows what the gate was told
- **WHEN** a Confluence attachment download is approved as a link
- **THEN** it is never returned inside the result, even when its real size turns out to fit the inline limit
- **AND** an attachment approved as inline that turns out too big is delivered as a link, except for a token that allows personal data only in reads, which is refused

### Requirement: Every gated call leaves one audit entry
The system SHALL write an audit entry for every gated call that records its decision (auto-accepted, approved, accepted via accept-all, accepted via temporary session, rejected, approval pending, denied unattended, denied scoped token, cancelled or error), the claimed reason, and the personal-data categories found, and SHALL record a cancelled call as "cancelled" when the client drops the request.

#### Scenario: Client drops the request
- **WHEN** the client cancels while the call waits for a decision
- **THEN** the audit entry for the call says cancelled

#### Scenario: Unexpected failure
- **WHEN** the gate exits without any decision branch recording one
- **THEN** a fallback entry with decision "error" is written

### Requirement: Check-policy predicts the gate outcome
The system SHALL let `privacyfence_check_policy` predict, without side effects other than an audit entry, whether a call would auto-accept, using the same rule order as the gate (the token's rules alone for a scoped token, otherwise the person's rules and grace window, then the organization's), ignoring rules whose covered tools do not include the tool asked about, and answering "unknown" when the result depends on fetched content.

#### Scenario: Read tool with a covering rule
- **WHEN** a covering rule exists for a review-gated read
- **THEN** the verdict is auto_accept and the reason notes that the personal-data scan can still force a card

#### Scenario: No rule
- **WHEN** no rule covers the call
- **THEN** the verdict is requires_review and suggested rules are listed
