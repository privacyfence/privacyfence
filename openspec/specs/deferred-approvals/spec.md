# deferred-approvals Specification

## Purpose
Deferred approvals let a gated tool call wait for a human decision without blocking the AI system indefinitely. A call that is not decided within a short hold window returns a structured pending result, the human decides on an approval card or in the approvals list, and the AI system collects the outcome by polling or by repeating the identical call. This capability also covers expiry, limits, per-person isolation and the feedback a person can attach to a denial.

## Requirements

### Requirement: Hold window and approval_pending result
The system SHALL hold a gated call for up to `web.approvals.hold_window_seconds` (default 30) waiting for a decision, and SHALL return an `approval_pending` result instead of releasing data when nobody has decided in that time.

#### Scenario: Undecided call returns approval_pending
- **WHEN** a write-gated tool call is made and no one decides within the hold window
- **THEN** the tool result has `status` equal to `approval_pending` and carries `approval_id`, `url`, `expires_at`, `pending_count`, `binder_url` and `message`
- **AND** the gated action has not taken place

#### Scenario: Decision inside the hold window is returned directly
- **WHEN** a person decides the card before the hold window ends
- **THEN** the original call completes with that decision (released on accept, denied on deny) and no `approval_pending` result is returned

### Requirement: Pending message adapts to the number of waiting approvals
The system SHALL report in `pending_count` how many approvals of the same person are waiting (including this one), and SHALL, when more than one is waiting and a binder address is known, word the `message` to point at the approvals list (`binder_url`) and to ask for one `privacyfence_await_approval` call covering every outstanding id.

#### Scenario: Single pending approval
- **WHEN** only one approval is waiting for the person
- **THEN** `message` tells the AI system to relay this result's `url` to the user and to call `privacyfence_await_approval` with this `approval_id`

#### Scenario: Several pending approvals
- **WHEN** a second gated call goes pending while another approval of the same person is waiting
- **THEN** `pending_count` is 2 or more and `message` refers to the binder url and to waiting for all approval ids together

### Requirement: Adaptive hold
The system SHALL, while `web.approvals.adaptive_hold` is true (the default), return `approval_pending` immediately, without waiting the hold window, for a gated call when the same person already has another undecided approval outstanding.

#### Scenario: Second call does not wait
- **WHEN** one approval of a person is still undecided and that person's AI system issues a different gated call
- **THEN** the second call returns `approval_pending` straight away

#### Scenario: Another person's approval does not count
- **WHEN** only a different person has an undecided approval
- **THEN** the call still waits the full hold window

#### Scenario: Adaptive hold switched off
- **WHEN** `web.approvals.adaptive_hold` is false
- **THEN** every gated call waits the full hold window regardless of other pending approvals

### Requirement: Pending lifetime, decision reuse window and limits
The system SHALL keep an undecided approval for `web.approvals.pending_ttl_seconds` (default 900), keep a decision available for collection for `web.approvals.ledger_ttl_seconds` (default 300), and SHALL refuse a new gated call with a message that too many approvals are pending when a person already has `web.approvals.max_pending_per_principal` (default 20) undecided approvals or the whole system has `web.approvals.max_pending` (default 50).

#### Scenario: Per-person limit reached
- **WHEN** a person already has the maximum number of undecided approvals and issues a gated call that is not identical to one already pending
- **THEN** the call is refused with a message naming the per-person limit and no new approval is created

#### Scenario: Identical call does not count against the limit
- **WHEN** a person at the limit repeats a call identical to one already pending
- **THEN** it is not refused for the limit and joins the existing approval

#### Scenario: One person cannot exhaust another's allowance
- **WHEN** one person is at their own limit
- **THEN** a different person can still create approvals

### Requirement: Repeating an identical call collects the decision
The system SHALL treat a repeated call as identical only when the whole request, the connector's policy arguments and the content shown on the approval card are unchanged, and SHALL release or deny such a repeat according to the stored decision without showing a second card.

#### Scenario: Approved write collected by repeating the call
- **WHEN** a write returned `approval_pending`, the person accepted, and the identical call is repeated within the decision reuse window
- **THEN** the call returns the real result and no new approval is created

#### Scenario: Changed content needs a new approval
- **WHEN** the repeated call differs in its arguments or in the content the card would show
- **THEN** it does not reuse the earlier decision and a new approval is created

#### Scenario: Decisions are per person
- **WHEN** two different people make the identical call
- **THEN** each gets their own approval and neither receives the other's decision

### Requirement: Writes are released once, reads can be reused
The system SHALL release an approved write at most once, so a later identical write needs a new approval, and SHALL let an approved or denied read decision be reused by identical reads until the decision reuse window ends.

#### Scenario: Second identical write after release
- **WHEN** an approved write has been released and the identical write is issued again
- **THEN** a new approval is requested

#### Scenario: Identical write while another call waits
- **WHEN** an identical write is issued while another call is still waiting on the same pending write
- **THEN** the second call is refused with a message that an identical write is already awaiting approval

#### Scenario: Repeated read
- **WHEN** a read was decided and the identical read is repeated within the reuse window, even from another session of the same person
- **THEN** the same decision applies without a new card, and a reused denial states that an earlier decision was reused and for how long such decisions are kept

### Requirement: Expiry is audited as expired and counts as denied
The system SHALL treat an approval left undecided past its pending lifetime as expired (never as approved), and SHALL record an `expired` audit entry for it, and for a decided write or read whose decision no call ever collected before the reuse window ended.

#### Scenario: Undecided approval times out
- **WHEN** an approval is not decided within `web.approvals.pending_ttl_seconds`
- **THEN** one `expired` audit entry is written, attributed to the AI system that made the request, and a later decision on the stale link is rejected

#### Scenario: Collected decision lapses silently
- **WHEN** a decision was already delivered to a caller (inside the hold window, or by a replayed read) and its reuse window ends
- **THEN** no `expired` entry is written for it

### Requirement: privacyfence_await_approval reports status only
The system SHALL provide the `privacyfence_await_approval` tool taking `approval_ids` and an optional `timeout_seconds`, SHALL long-poll until any listed approval leaves `pending` or the timeout passes, and SHALL return a map from each id to one of `pending`, `approved`, `denied`, `expired` or `unknown`, never any gated content.

#### Scenario: Status values
- **WHEN** an id is undecided, accepted (including accept-and-always-allow or auto-accepted by a rule), denied, timed out, or not known to the caller
- **THEN** its status is `pending`, `approved`, `denied`, `expired` and `unknown` respectively

#### Scenario: Timeout is clamped
- **WHEN** `timeout_seconds` is below 1 or above 120
- **THEN** the wait uses 1 or 120 seconds respectively

#### Scenario: Other person's id
- **WHEN** the id belongs to a different person
- **THEN** it is reported as `unknown`

#### Scenario: Empty list
- **WHEN** `approval_ids` is empty
- **THEN** an empty result is returned immediately

### Requirement: Approvals list with grouping and batch decisions
The system SHALL show each person only their own undecided approvals on the `/approvals` page, newest first, grouped by connector and operation, and SHALL let them approve or deny a selected set through `POST /api/approvals/batch/decide`, which accepts only `accept` or `deny` per item and reports one outcome per item of `applied`, `already_decided`, `unknown` or `not_batchable`.

#### Scenario: Confirmation dialogs and PII-forced cards are not batchable
- **WHEN** a batch includes a confirmation or selection dialog, or a card that needs its own PII confirmation
- **THEN** that item is reported `not_batchable` and the list explains why it has no checkbox

#### Scenario: Batch rejects bad input
- **WHEN** the body is not JSON, has no items, has more items than `web.approvals.max_pending`, or contains an item with another result such as accept-and-always-allow
- **THEN** the request is refused with status 400

#### Scenario: Batch endpoint takes no feedback
- **WHEN** the batch body contains a `note` or `intent`
- **THEN** the request is refused with status 400

#### Scenario: Already decided item
- **WHEN** an item was decided elsewhere or appears twice in the batch
- **THEN** its outcome is `already_decided` and the rest of the batch is still applied

### Requirement: Deciding a card, with intent and note on denial
The system SHALL accept a single decision at `POST /api/approvals/{id}/decide`, SHALL let only a deny carry an `intent` (one of `stop`, `wrong_target`, `rewrite`, `different_approach`) and a free-text `note` of at most 500 characters, and SHALL answer 409 `already_decided` when the approval was already decided.

#### Scenario: Note on an approval is refused
- **WHEN** a decision with result `accept` includes `note` or `intent`
- **THEN** the response is 400 and nothing is decided

#### Scenario: Invalid feedback is refused
- **WHEN** a deny has an unknown intent, a note that is not a string, or a note longer than 500 characters after cleaning
- **THEN** the response is 400 with a message that does not repeat the note

#### Scenario: Note is cleaned
- **WHEN** a note contains control, bidirectional-override or zero-width characters or runs of more than two line breaks
- **THEN** those characters are removed and the line breaks collapsed to two before use, keeping ordinary line breaks

#### Scenario: Double decision
- **WHEN** a second decision arrives for an approval already decided
- **THEN** the response is 409 with status `already_decided` and the first decision stands

#### Scenario: Only denial feedback length and intent are audited
- **WHEN** a denial carries a note
- **THEN** the audit entry records the intent and the note's character count, not the note text

### Requirement: Denial feedback text reaches the AI system
The system SHALL give the AI system a denial message that starts with "Request denied by user.", followed by the chosen intent's guidance and the note, where the note is introduced by a fixed label and written as a JSON-quoted string.

#### Scenario: Plain denial
- **WHEN** a person denies with no intent and no note
- **THEN** the message is "Request denied by user." followed by an instruction not to retry the same call and to ask the user how to proceed

#### Scenario: Denial with intent and note
- **WHEN** a person denies with intent `wrong_target` and a note
- **THEN** the message names the chosen label ("Wrong target"), gives that intent's guidance, and ends with the labelled JSON-quoted note

#### Scenario: Reused earlier denial
- **WHEN** a denial is collected from an earlier decision of an identical request
- **THEN** the message says the user was not asked again and that PrivacyFence reused the denial made some time ago

#### Scenario: Collected through await
- **WHEN** a denied approval had an intent or note and `privacyfence_await_approval` reports it
- **THEN** the result has an extra `denial_feedback` key mapping the approval id to `intent`, `note` and `guidance` (each null when absent), and the key is absent when no denied id has feedback
