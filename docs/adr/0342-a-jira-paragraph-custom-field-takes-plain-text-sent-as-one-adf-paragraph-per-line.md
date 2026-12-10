# ADR 0342: A Jira Paragraph custom field takes plain text, sent as one ADF paragraph per line

## Status

Accepted — 2026-12-10. Implemented.

## Context

Issue [#1236](https://github.com/privacyfence/privacyfence/issues/1236): `jira_update_issue` could not fill a Paragraph (multi-line text) custom field such as User story. Jira Cloud's REST API v3, which this client uses, takes Atlassian Document Format (ADF) for rich-text fields like `description`, and `custom_fields` sent the agent's string unchanged, so Jira answered 400.

## Decision

- `resolve_custom_field` turns a string value for a field whose schema `custom` type is `com.atlassian.jira.plugin.system.customfieldtypes:textarea` into an ADF document with one paragraph per line (`_text_to_adf(..., line_paragraphs=True)`). CRLF counts as one line break. An empty line is an empty paragraph, never an empty text node. A dict value, such as an ADF document the agent built, and JSON null pass through unchanged.
- The mention markup (an at sign, a name in square brackets, then an account id in parentheses) becomes a mention node. The connector already finds mention ids in ADF values, resolves them and overwrites each label with the directory name before the card and the write ([ADR 0118](0118-an-approver-sees-atlassians-name-for-every-mentioned-or-assigned-account.md)).
- `description` and comments keep one paragraph per call.

## Alternatives considered

- **One paragraph with `hardBreak` nodes.** One paragraph per line is what Jira's editor stores for each Enter, and a blank line stays a visible empty paragraph.
- **Converting every string custom field to ADF.** Single-line text fields (`customfieldtypes:textfield`) take plain strings, and Jira would refuse ADF there.
- **Asking the agent to send ADF itself.** The agent cannot see the field's schema, and the reporter's agent sent plain text in every attempt.

## Consequences

- A Paragraph field is filled with plain text. Other string custom fields are unchanged.
- Whether Jira accepts an ADF paragraph with empty `content` was not checked against a live site; the live check in the pull request covers it.

## Related

- [ADR 0118](0118-an-approver-sees-atlassians-name-for-every-mentioned-or-assigned-account.md) — mentions in rich text
- [ADR 0135](0135-the-jira-field-list-is-auto-approved.md)
- [`jira.py`](../../src/privacyfence/connectors/jira.py), [`jira_client.py`](../../src/privacyfence/jira_client.py)
