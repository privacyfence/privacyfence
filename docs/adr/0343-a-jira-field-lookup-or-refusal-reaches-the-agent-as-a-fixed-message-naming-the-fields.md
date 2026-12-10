# ADR 0343: A Jira field lookup or refusal reaches the agent as a fixed message naming the fields

## Status

Accepted — 2026-12-10. Implemented.

## Context

Issue [#1236](https://github.com/privacyfence/privacyfence/issues/1236): A failed `jira_update_issue` or a custom field that could not be found reached the agent only as "Tool call failed. See the PrivacyFence log for details.", because `_fetch` wraps every client error in a bare `RuntimeError`, which `safe_errors.public_message` replaces with the generic text. `docs/atlassian-setup.md` said the agent was told which field failed.

## Decision

- `jira_client.JiraFieldProblemError` (a `JiraClientError`) carries the full diagnostic as `str()` for the log and a `public_text` written by `jira_client.py`.
- A field lookup that finds no field or several raises it with the lookup's own sentence as `public_text`.
- `update_issue` reads the keys of Jira's per-field `errors` and labels each: the site's field name and id when the key is a field already in the field cache (the cache is never fetched there), else the key itself when it is identifier-shaped (letter first, then letters, digits and underscores, at most 64 characters). Other keys, `message` and `errorMessages` are dropped, at most 20 labels are kept, and a name is cut at 80 characters. With no label left the error stays a plain `JiraClientError`. Jira's error values and messages are never in `public_text`.
- The connector's `_fetch` turns it into `JiraFieldError`, a named `RuntimeError` subclass that `public_message` passes, and `safe_errors.py` lists it among the trusted subclasses ([ADR 0106](0106-google-not-found-and-not-shared-errors-reach-the-agent.md)).

## Alternatives considered

- **Forwarding Jira's own error wording.** It is third-party text, which `safe_errors` never forwards. The field names and ids are enough to act on, and the agent can already read them through the auto-approved `jira_list_fields`.

## Consequences

- Field names written by a Jira admin, and the identifier-shaped keys of Jira's per-field errors, reach the agent in an error, capped at 80 characters per name and 20 fields, as the names already do through `jira_list_fields`.
- `jira_create_issue` and the read tools keep the generic message.

## Related

- [ADR 0106](0106-google-not-found-and-not-shared-errors-reach-the-agent.md)
- [ADR 0135](0135-the-jira-field-list-is-auto-approved.md)
- [ADR 0339](0339-jira-parent-is-set-with-parent-key-and-epic-link-is-refused.md)
- [`jira.py`](../../src/privacyfence/connectors/jira.py), [`jira_client.py`](../../src/privacyfence/jira_client.py)
