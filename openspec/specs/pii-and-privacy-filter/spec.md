# pii-and-privacy-filter Specification

## Purpose
This capability protects personal data on its way from connected systems to the AI system. A local, pattern-based personal-data check scans what a read approval card would release and, when it finds something, tints the card and demands a second confirmation. A separate privacy filter lets an administrator or person set whole categories of data (message body, file list, notes and so on) to allow, redact or block before the data reaches the approval card, the audit log or the AI system.

## Requirements

### Requirement: PII check scans reads, not writes
The system SHALL run the personal-data check over the content a review-gated (read) tool is about to release, and SHALL NOT use it as a confirmation gate for write tools, whose drafted content is only scanned for an informational, non-blocking flag; the one write exception is a Drive upload whose payload is scanned like a read.

#### Scenario: Read content with a match
- **WHEN** a read tool's content contains a recognised personal-data pattern
- **THEN** the approval card shows the matched category names and the read is treated as personal data

#### Scenario: Write content
- **WHEN** a write tool's drafted content contains a recognised pattern
- **THEN** the card may show a neutral informational flag but no second confirmation is required and the audit entry's personal-data field is not set for it

#### Scenario: Upload of external content
- **WHEN** a Drive upload supplies text extracted from the file and it matches a pattern
- **THEN** it is treated like a read: tinted card, second confirmation and the personal-data audit field set

### Requirement: Categories and languages detected
The system SHALL detect a fixed set of personal-data categories with local pattern matching and no network access.

#### Scenario: Financial and network categories
- **WHEN** text is scanned
- **THEN** these categories are detected: IBAN (only without spaces and only when its checksum is valid), credit card number (13 to 19 digits with a valid Luhn checksum, a card-like grouping and a plausible length for its first digit), IP address, and financial figures (an amount next to a currency symbol or code)

#### Scenario: National identifier categories
- **WHEN** text is scanned
- **THEN** these categories are detected: Hungarian TAJ number, Hungarian tax ID, Hungarian ID card number, German tax ID, German social insurance number, US Social Security Number and UK National Insurance number

#### Scenario: Keyword categories
- **WHEN** text is scanned
- **THEN** personal-data and salary keywords in Hungarian, German and English are detected

#### Scenario: Valid IBAN without spaces
- **WHEN** text contains an IBAN written without spaces that passes the checksum
- **THEN** "IBAN (bank account number)" is reported

#### Scenario: Look-alike identifiers
- **WHEN** text contains a long alphanumeric identifier that fails the IBAN checksum, or a Luhn-valid digit run grouped in pairs, or digits that are one side of a decimal number
- **THEN** no IBAN or credit-card category is reported for it

#### Scenario: Keyword in another language
- **WHEN** text contains a keyword such as a salary or date-of-birth label in Hungarian, German or English
- **THEN** the matching personal-data or salary category is reported, accented and unaccented Hungarian spellings both matching

#### Scenario: Case sensitivity
- **WHEN** a Hungarian ID card, German social insurance or UK National Insurance pattern is written in lowercase
- **THEN** it is not matched, because those three patterns are case-sensitive

### Requirement: Email addresses and phone numbers are not detected
The system SHALL NOT report email addresses or phone numbers as personal data, in any language.

#### Scenario: Email signature
- **WHEN** a message body contains only an email address and a phone number
- **THEN** no category is reported

### Requirement: Detection settings
The system SHALL read `pii_detection.enabled` (default true), `pii_detection.detect_ip_addresses` (default true) and `pii_detection.detect_financial_figures` (default true) from the settings file, SHALL report no categories at all while the check is disabled, and SHALL let the IP address and currency categories be switched off individually while all other categories stay on whenever the check is on.

#### Scenario: Check disabled
- **WHEN** `pii_detection.enabled` is false
- **THEN** no read content is flagged

#### Scenario: One optional category off
- **WHEN** `pii_detection.detect_ip_addresses` is false
- **THEN** IP addresses are not flagged but other categories still are

#### Scenario: Install-wide settings reload
- **WHEN** an administrator changes the organization's `pii_detection` section
- **THEN** every signed-in person's detection state is refreshed without a restart

### Requirement: Card tint and second confirmation
The system SHALL, when a read's content matched, tint the approval card, SHALL require a second explicit "are you sure" confirmation after the person chooses Allow once or Always allow, SHALL treat declining that confirmation as a deny of the whole request, and SHALL still require the card when a rule would otherwise auto-accept the call.

#### Scenario: Rule covers the call but content has personal data
- **WHEN** an always-allow rule matches a read and its content contains a flagged category
- **THEN** the call is not auto-accepted and a card is shown

#### Scenario: Person declines the second confirmation
- **WHEN** the person clicks Allow once and then cancels the personal-data confirmation
- **THEN** the request is denied

#### Scenario: Flagged cards cannot be batch-decided
- **WHEN** a card needs its own personal-data confirmation
- **THEN** it cannot be approved from the approvals list and is not re-evaluated automatically when a rule is added

### Requirement: Personal data without a person present
The system SHALL deny immediately, naming the categories found but never the matched text, a flagged read that arrives in an unattended session or with a scoped token unless the token's personal-data allowance covers that tool.

#### Scenario: Unattended session
- **WHEN** a flagged read is made in an unattended session
- **THEN** the call is denied with a message listing the category names and that a person's confirmation is needed even when a rule covers the call, and `denied_unattended` is audited

#### Scenario: Scoped token without allowance
- **WHEN** a flagged read is made with a scoped token that does not allow personal data for that tool
- **THEN** the call is denied and `denied_scoped_token` is audited

### Requirement: Only category names are shown and recorded
The system SHALL show and record only the names of matched categories, never the matched text, and SHALL, only when `pii_detection.audit_match_details` is true (default false, applied at restart), also record in the audit entry's match details a "category: text" entry per category for an approved request.

#### Scenario: Default
- **WHEN** audit_match_details is off and content matches
- **THEN** the audit entry lists the categories and the personal-data flag but no matched text

#### Scenario: Trial capture on approved request
- **WHEN** audit_match_details is on and a flagged read is approved
- **THEN** keyword categories record the matched word, and categories whose match is itself the value (bank and card numbers, IP addresses, currency amounts and every national ID or insurance number) record it with all but its first two and last two letters or digits masked, keeping separators

#### Scenario: Trial capture on denied request
- **WHEN** audit_match_details is on and the request is not approved
- **THEN** the match details contain only the fixed text "User confirmed: details hidden"

### Requirement: pii_gate value in check_policy
The system SHALL report in the result of `privacyfence_check_policy` a `pii_gate` value describing how the personal-data check applies to the tool, with a human-readable `pii_gate_detail` whenever it is not `none` or `allowed_by_token`.

#### Scenario: No gate
- **WHEN** the tool is ungated, or is a write tool whose content is not scanned
- **THEN** `pii_gate` is `none`

#### Scenario: Read the check applies to
- **WHEN** a read is made without a scoped token, or with a token that does not allow personal data for it
- **THEN** `pii_gate` is `applies`

#### Scenario: Download allowed only inline
- **WHEN** a download's personal-data allowance applies only when the file comes back inside the result
- **THEN** `pii_gate` is `allowed_unless_inline`

#### Scenario: Interactive read
- **WHEN** a review-gated tool is checked without a scoped token
- **THEN** `pii_gate` is `applies` and the detail says the scan always applies

#### Scenario: Token allows personal data
- **WHEN** a scoped token that allows personal data in reads checks a tool in that allowance
- **THEN** `pii_gate` is `allowed_by_token`

### Requirement: Privacy filter policies per category
The system SHALL apply, before data reaches the approval card, the audit log's filtered data or the AI system, a policy of `allow`, `redact` or `block` per category for these settings groups: `privacy` (Gmail), `drive_privacy`, `slack_privacy`, `contacts_privacy`, `tasks_privacy` and `confluence_privacy`, each with a `default_policy` and a `categories` map, using the group's `default_policy` for a category not listed.

#### Scenario: Allow
- **WHEN** a category's policy is `allow`
- **THEN** its data passes unchanged

#### Scenario: Block text
- **WHEN** a text category's policy is `block`
- **THEN** the text becomes the fixed marker "[BLOCKED BY PRIVACY FILTER]"

#### Scenario: Redact text
- **WHEN** a text category's policy is `redact`
- **THEN** the text becomes a placeholder stating how many characters were withheld and disclosing nothing else

#### Scenario: List categories
- **WHEN** a list-shaped category (attachments, channels, files, folder entries) is `redact` or `block`
- **THEN** the list is returned empty in both cases

#### Scenario: Empty values
- **WHEN** a value is empty
- **THEN** it passes through unchanged whatever the policy

#### Scenario: Write tools
- **WHEN** a write tool is called
- **THEN** it does not pass through the privacy filter

### Requirement: Privacy filter configuration is validated at startup
The system SHALL refuse to start when a privacy-filter group is present but not a mapping, has a `default_policy` or category policy other than `allow`, `redact` or `block`, or has `categories` that is not a mapping, and SHALL, for a group missing altogether, use `allow` on a normal install and `block` on an organization-managed install.

#### Scenario: Typo in a policy
- **WHEN** a category policy is set to an unrecognised value
- **THEN** startup fails with a configuration error naming the setting instead of letting data through

#### Scenario: Missing group in an organization install
- **WHEN** an organization-managed install has no `slack_privacy` section
- **THEN** every Slack category resolves to `block`

#### Scenario: Install-wide edit reaches everyone
- **WHEN** an administrator edits the privacy policy on the Admin page
- **THEN** every signed-in person's policy is refreshed without a restart and an absent group stays `block`

### Requirement: Consistency warning for overlapping Drive categories
The system SHALL log a warning at startup when only one of `drive_privacy.file_list` and `drive_privacy.file_metadata` is `allow`, because a file's name and owners can still reach the AI system through the tool whose category is still allowed.

#### Scenario: Metadata restricted but list allowed
- **WHEN** `file_metadata` is `block` and `file_list` is `allow`
- **THEN** a warning says names and owners still reach the AI system through the Drive list tool

#### Scenario: Both alike
- **WHEN** both categories have the same restriction, or neither is configured
- **THEN** no warning is logged
