# always-allow-rules Specification

## Purpose
Always-allow rules let a person decide in advance which gated calls are accepted without an approval card. A rule names a scope (a folder, label, channel, project and so on), the verbs it allows and optional conditions. This capability covers how rules are stored and evaluated, how an AI system can ask what a call would get and which rule would cover it, how it can propose a change that only a person can confirm, how personal settings move between installs, and the short same-file grace window that "Allow once" can start.

## Requirements

### Requirement: Rules are stored in the auto_accept section and applied without restart
The system SHALL keep each person's rules in the `auto_accept` section of the settings file as scope rows, SHALL apply a change made through Settings, an approval card's "Always allow" button or a confirmed proposal to later calls straight away without a restart, and SHALL ignore a malformed rule entry instead of failing or treating it as a match.

#### Scenario: New rule takes effect immediately
- **WHEN** a person confirms a new rule for a connector operation
- **THEN** the next gated call of that operation that the rule covers is accepted without a card

#### Scenario: Undecided cards are re-evaluated
- **WHEN** a rule is added that covers an approval card nobody has answered yet and the card is not forced to ask by a personal-data finding
- **THEN** that approval is resolved as auto-accepted by the rule without anyone opening it

#### Scenario: Malformed entry
- **WHEN** a rule entry lacks an id, a predicate or a non-empty list of operations, or has conditions of the wrong shape
- **THEN** that entry is dropped and the other rules still apply

#### Scenario: Old rule format refused
- **WHEN** the settings file still contains the retired `auto_accept_rules` or `auto_accept_grants` sections
- **THEN** startup is refused with a configuration error telling the person to remove them and recreate the rules on the Auto-accept settings page

### Requirement: Rule matching is first match, additive and fail-closed
The system SHALL accept a call by a rule only when the rule lists the call's operation, its scope matches the call and every condition holds, SHALL treat rules as additive (no rule denies), and SHALL treat an unknown scope, an unknown condition or a rule that errors while being evaluated as not matching.

#### Scenario: Rule for another operation
- **WHEN** a rule covers a different operation than the call
- **THEN** it is not used for the call

#### Scenario: Condition not met
- **WHEN** a rule's scope matches but one of its conditions does not hold
- **THEN** the call is not accepted by that rule

#### Scenario: Several rules match
- **WHEN** more than one rule would match
- **THEN** the call is accepted and attributed to the first matching rule in configured order

#### Scenario: Rule-exempt tools
- **WHEN** the tools that set Drive file tags or tag a folder tree are called
- **THEN** no rule can accept them and an approval is always required

### Requirement: Rules are scopes plus verbs
The system SHALL express a rule as a scope (such as a Drive folder, a Gmail label or sender domain, a Slack channel, a calendar, a Jira project, a task list or an unconditional scope for Gmail drafts) together with a set of the nine verbs `read`, `download`, `search`, `add`, `update`, `restructure`, `move`, `send` and `delete`, and SHALL offer on an approval card only the "Always allow" scopes that actually contain the item on the card.

#### Scenario: Scope only offered when it applies
- **WHEN** an approval card is shown for a Drive file that has a parent folder and is owned by the person
- **THEN** the card can offer both a folder scope and an "if I own it" scope, each as its own button

#### Scenario: No matching scope
- **WHEN** no scope contains the item, or the tool has no rule scope (for example Gmail filter tools)
- **THEN** the card offers only Deny and Allow once

#### Scenario: Rule id does not depend on the verbs
- **WHEN** two rules have the same scope, value and conditions but different operations
- **THEN** they are stored as one rule whose operations are the union, with the same id

### Requirement: privacyfence_check_policy previews a call's outcome
The system SHALL provide `privacyfence_check_policy`, taking `connector`, `tool`, `reason` and optional `args`, which SHALL return the gate (`auto`, `review` or `popup`), a verdict of `auto_accept`, `requires_review` or `unknown`, the matched rule name and id and its source (`person`, `organization`, `token` or null), a reason, and `suggested_rules`, without making the call.

#### Scenario: Ungated tool
- **WHEN** the tool's gate is `auto`
- **THEN** the verdict is `auto_accept`, no rule is matched, and `suggested_rules` is empty

#### Scenario: Covered by an argument-only rule
- **WHEN** a rule whose scope and conditions can be decided from the call's arguments covers the call
- **THEN** the verdict is `auto_accept` and the matched rule id is returned

#### Scenario: Depends on fetched content
- **WHEN** a configured rule can only be decided from the data the call would fetch
- **THEN** the verdict is `unknown` and the reason says it depends on the fetched item

#### Scenario: Unknown tool or connector
- **WHEN** the connector or tool is not known
- **THEN** the call is rejected with an error naming what is unknown

#### Scenario: Preview is audited
- **WHEN** the tool is called
- **THEN** a `policy_check` audit entry is written

### Requirement: Suggested rules for an uncovered call
The system SHALL return in `suggested_rules` for a call not already covered, narrowest first, entries with `group`, `label`, `value`, `value_known`, `verb` and `operation`, built from the call's own arguments, SHALL return none for a call that a standing rule already covers, and SHALL never suggest an unconditional rule.

#### Scenario: Resource named in the arguments
- **WHEN** a Drive write names a file whose folder is known from the arguments
- **THEN** a suggestion with that folder as `value` and `value_known` true is returned

#### Scenario: Resource only known at run time
- **WHEN** the rule would name a resource the call reaches only while it runs
- **THEN** the suggestion has `value` null and `value_known` false

#### Scenario: Covered by a same-file grace window
- **WHEN** the verdict is `auto_accept` only because of a grace window
- **THEN** suggestions are still returned because a standing rule is still owed

### Requirement: pii_gate in check_policy
The system SHALL report `pii_gate` in the preview result as `none` for ungated tools and for writes that are never scanned, and otherwise as `applies`, `allowed_by_token` or `allowed_unless_inline` depending on whether a scoped token lifts the personal-data check, with an explanatory `pii_gate_detail`, and SHALL set `pii_gate_may_apply` for reads.

#### Scenario: Read without a scoped token
- **WHEN** a review-gated read is checked on a call not made with a scoped token
- **THEN** `pii_gate` is `applies` and the reason notes that content scanning can still force a popup even when a rule matches

#### Scenario: Write that is not scanned
- **WHEN** a popup-gated write that is not a scanned upload is checked
- **THEN** `pii_gate` is `none`

### Requirement: privacyfence_list_policy shows the person's rules
The system SHALL provide `privacyfence_list_policy`, which SHALL return `rules` (the person's own), `organization_rules` (read-only, from the administrator) and `scope_groups` (the scopes, the verbs each can govern and whether a value is needed), with for each rule its id, a sentence, connector, scope, value, operations, verbs with their family (`read`, `write`, `send`, `destructive`), conditions and covered tools, and SHALL write a `policy_listed` audit entry.

#### Scenario: Listing rules
- **WHEN** the tool is called
- **THEN** each rule is returned sorted by its sentence and the call is audited

### Requirement: Policy changes proposed by the AI need a person's confirmation
The system SHALL let an AI system propose adding, updating or removing a rule through `privacyfence_propose_policy_change` (`operation` of `add`, `update` or `remove`), SHALL always wait for a person to confirm a dialog describing the change before writing anything, and SHALL return `confirmed`, `changed`, `description` and `rule_ids` once confirmed.

#### Scenario: Validation before any dialog
- **WHEN** the `rule_id` is unknown, the verbs are empty or not governable by the chosen `group`, or a group that needs a value is given none
- **THEN** the call fails with an error and no dialog is shown

#### Scenario: Organization rule
- **WHEN** `rule_id` names a rule set by the organization
- **THEN** the call fails saying only an administrator can change it

#### Scenario: Person declines
- **WHEN** the person cancels the confirmation
- **THEN** the call is refused as denied by the user, nothing is written, and a `rejected` audit entry is recorded

#### Scenario: Unattended session
- **WHEN** the connection has been marked unattended
- **THEN** the call is refused immediately with a message that a config change needs a human present, and `denied_unattended` is audited

#### Scenario: Scoped token
- **WHEN** the call is made with a scoped token
- **THEN** it is refused with a message that a scoped token cannot change rules

#### Scenario: Update replaces
- **WHEN** an `update` is confirmed
- **THEN** the named rule is removed and the new group, value and verbs are added in its place

#### Scenario: No difference
- **WHEN** the confirmed change adds nothing that is not already present
- **THEN** `changed` is false and a `policy_bridge_proposal_no_op` entry is audited

### Requirement: Same-file grace window after Allow once
The system SHALL, when a person chooses Allow once on certain repeatable Drive, Docs and Sheets write operations, accept further calls of the same operation on the same file for 300 seconds without a card, SHALL keep that window only in memory (never as a stored rule), and SHALL NOT offer it for one-shot or destructive operations such as moving, copying, uploading, replacing a file's whole content, adding or renaming sheets, deleting rows or columns, or tagging.

#### Scenario: Repeated edits to one file
- **WHEN** a person allows one range write on a spreadsheet and the same tool is then called on the same spreadsheet within five minutes
- **THEN** the second call is accepted without a card, attributed to the session grace window rather than to a stored rule

#### Scenario: Different file
- **WHEN** the same operation is called on another file
- **THEN** a card is shown

#### Scenario: Restart
- **WHEN** the daemon restarts
- **THEN** no grace window survives

### Requirement: Personal settings export
The system SHALL export a person's own always-allow rules and personal step-up level as a JSON document with format `privacyfence-personal-settings` and format version 1, SHALL leave out custom (hand-written) rules and note that, SHALL drop internal former ids, and SHALL list what is not portable (connector sign-ins, passkeys, scoped tokens, privacy filter and PII detection, install settings, audit log).

#### Scenario: Export contents
- **WHEN** a person exports their settings
- **THEN** the document has the format name, format version, export time in UTC, source mode and version, the rules, the step-up scope and a `not_portable` list

#### Scenario: Custom rules omitted
- **WHEN** the person has a hand-written rule with no catalogue scope
- **THEN** it is not exported and the not-portable list gains a "Custom rules" entry

### Requirement: Personal settings import is merge-only
The system SHALL import a personal settings file by previewing, per rule, one of `add`, `extend`, `present` or `skip`, and on confirmation SHALL only add rules, extend existing rules with more tools, and widen the personal step-up level, never removing or narrowing anything, and SHALL NOT trust ids or verb lists in the file.

#### Scenario: Rejected files
- **WHEN** the file is larger than 262,144 bytes, is not JSON or not this format, has no rules section, has more than 500 rules, or comes from a newer format version
- **THEN** the import is refused with a message safe to show, and a newer-version file is told to update the install

#### Scenario: Unreadable or oversized entries
- **WHEN** a rule entry is malformed or has a value that is too long or has too many items
- **THEN** it is left out and the preview counts and warns about it

#### Scenario: Rule skipped
- **WHEN** a rule is custom, uses a tool unknown to this version, or cannot be compiled
- **THEN** its status is `skip` with a reason and it is not written

#### Scenario: Extend and present
- **WHEN** a file rule already exists with the same tools, or exists with fewer tools
- **THEN** it is reported `present`, or `extend` with the number of added tools

#### Scenario: Step-up level only widens
- **WHEN** the file sets a step-up level
- **THEN** it is applied only if passkey step-up is on and the level is wider than both the install's floor and the person's current level, otherwise it is reported unchanged or skipped

#### Scenario: Preview warns about ids
- **WHEN** at least one rule would be added or extended
- **THEN** the preview warns that rules name resources by id and only match when the same accounts are connected

### Requirement: Outdated rule state
The system SHALL treat a stored rule as outdated when the verbs it already has imply operations (for example a tool added in a later release) that the rule does not carry, SHALL name the tools that would be unblocked, and SHALL NOT widen a stored rule except through an explicit, confirmed update.

#### Scenario: Tool added after the rule was saved
- **WHEN** a release adds a tool belonging to a verb a stored rule already has
- **THEN** the rule is reported as missing that tool, and the new tool still requires approval until the person updates the rule

#### Scenario: Hand-written or per-tool rule
- **WHEN** the rule's predicate is not in any catalogue, or it is a per-tool upstream "always allow" rule
- **THEN** it is never reported as missing operations
