# ADR 0344: Jira custom_fields takes a field id as well as its display name

## Status

Accepted — 2026-12-10. Implemented.

## Context

Issue [#1236](https://github.com/privacyfence/privacyfence/issues/1236): `custom_fields` matched display names only, so `customfield_10043` failed with "no Jira field named", although the read tools already take ids through `resolve_fields`. A name shared by two fields had no way out.

## Decision

- The field lookup first matches a field whose id equals the reference exactly (after trimming whitespace, case-sensitive), then falls back to a case-insensitive name match. Several name matches raise an error that asks for one of the listed ids.
- `JiraClient.custom_field_name` returns the display name for an id or a name. The connector uses it so the approval card, the changed list and the written heading name the field by its display name even when the agent gave the id. Error messages and the duplicate check keep the agent's reference, and the same field named once by name and once by id is refused as set twice.
- The `custom_fields` parameter description says so.

## Alternatives considered

- **Keeping `custom_fields` names-only.** The read tools already take ids, and a name shared by two fields had no way out.
- **A separate parameter for ids.** It would split one concept across two parameters, and an id never collides with a name, so one parameter is enough.

## Consequences

- An id is matched exactly and before any name.
- The card shows the field's display name.

## Related

- [ADR 0342](0342-a-jira-paragraph-custom-field-takes-plain-text-sent-as-one-adf-paragraph-per-line.md)
- [ADR 0343](0343-a-jira-field-lookup-or-refusal-reaches-the-agent-as-a-fixed-message-naming-the-fields.md)
- [ADR 0339](0339-jira-parent-is-set-with-parent-key-and-epic-link-is-refused.md)
- [ADR 0135](0135-the-jira-field-list-is-auto-approved.md)
- [`jira.py`](../../src/privacyfence/connectors/jira.py), [`jira_client.py`](../../src/privacyfence/jira_client.py)
