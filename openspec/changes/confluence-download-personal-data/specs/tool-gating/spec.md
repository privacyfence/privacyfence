## MODIFIED Requirements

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
- **WHEN** a Confluence attachment download is approved as a link or as inline
- **THEN** it is delivered that way even when its real size turns out to fit or not fit the inline limit
- **AND** a token that allows personal data only in reads is refused, not given a link, when an attachment approved as inline turns out too big

