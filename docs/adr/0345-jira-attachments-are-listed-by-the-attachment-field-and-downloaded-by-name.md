# ADR 0345: Jira attachments are listed by the Attachment field and downloaded by name

## Status

Accepted — 2026-12-14. Implemented.

## Context

Issue [#1241](https://github.com/privacyfence/privacyfence/issues/1241): Claude could not save a designer's HTML export or SVG from a Jira issue into a repository. `jira_get_issue` with `fields: ["Attachment"]` already returned the attachments, with Jira's API links, but no tool fetched their content. `confluence_download_attachment` solves the same problem for Confluence ([ADR 0092](0092-the-inline-download-limit-caps-the-tool-result-at-100000-bytes.md), [ADR 0341](0341-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md)).

## Decision

- **No `jira_list_attachments` tool.** `jira_get_issue` with `fields: ["Attachment"]` lists them behind the same approval. Each entry is reshaped to `{id, name, mime_type, size_bytes, created, author}` with no API link. The reshaping is in `simplify_field_value`, so `jira_search_issues_with_fields` and the Attachment column of `jira_export_issues` change shape too.
- **`jira_download_attachment` copies Confluence's inline-or-link delivery and its binding rule.** A file within the inline limit comes back inline; a larger one, such as a typical few-hundred-KB HTML export, comes back as a one-time `download_url` that the agent fetches and saves. The limit of ADR 0092 is unchanged. The call is gated for review. A call approved as a link is never returned inline.
- **An attachment is named by file name**, with an optional `attachment_id` for two files with one name, which Jira allows. The call refuses and lists the ids, dates and sizes rather than guess. The refusal is a named `JiraAttachmentChoiceError`, because `safe_errors.public_message()` would otherwise replace it with the generic text and the agent would never see which ids to pass (ADR 0106, 0343). Its text holds only the agent's own file name and Jira's ids, dates and sizes.
- **The tool is not in the personal-data tool sets** (`PERSONAL_DATA_RULE_TOOLS`, `PERSONAL_DATA_INLINE_READ_TOOLS`; ADR 0173, 0338, 0341). A scoped token whose scan finds personal data in an attachment is denied, and a person decides on a card. The scan reads only text, PDF, .docx, .pptx and .xlsx files up to 5 MB; an SVG, a zip, a larger file or a failed preview reaches the gate unscanned, so a rule that covers the project's downloads lets those through without a card (ADR 0341, "Content that stays unscanned"). Copying the personal-data wiring of Confluence was rejected for now: the owner asked for approval-gated download only, and it widens what a routine may take without a person. A follow-up can add it, with its own ADR.
- **The download error carries no URL and is raised `from None`.** Jira redirects to Atlassian's media host with a short-lived token in the URL, and `requests` drops the Authorization header on the host change. The message is `fetch_attachment_bytes failed: HTTP <code>` or the exception type name. At DEBUG log level urllib3 still logs the redirect path with its query string, and `safe_errors` does not redact a `token=` query value; this is accepted here and named as a follow-up. The file name the agent receives is Jira's raw `filename`; only staging reduces it to a base name. The extra `get_issue_attachments` call is deliberate: `get_issue` fetches all fields but the client does not keep the attachments.
- **`Verb.DOWNLOAD` is added to `approved_project_keys`**, so "Always allow" can propose a project rule that covers downloads, and the Jira `read` grant capability names `jira.download_attachment`, as Confluence's does. Existing stored rules keep their own operations and are not widened. `i_am_reporter` and `i_am_assignee` do not cover downloads. The recipe format of `privacyfence-sync` (`sync/`, `plugins/`) is untouched, as in ADR 0341.
- **Unlike Confluence (ADR 0341) the reads-only refusal is absent**, because no scoped token can lift the scan for this tool, so an inline estimate that turns out too big is delivered as a link.

## Alternatives considered

- **A separate list tool.** Rejected: a duplicate approval and a larger surface for what `jira_get_issue` already returns.
- **Raising the inline limit, or an inline-text exception for HTML and SVG.** Rejected for the reasons of ADR 0092; the owner chose the link.

## Consequences

- A designer's HTML export reaches a repository through a one-time link after one approval.
- The Attachment field no longer carries `content` or `thumbnail` links, in any Jira read.
- A rule covering a project's downloads can release an unscanned file without a card.

## Related

- [ADR 0092](0092-the-inline-download-limit-caps-the-tool-result-at-100000-bytes.md)
- [ADR 0341](0341-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md)
- [ADR 0343](0343-a-jira-field-lookup-or-refusal-reaches-the-agent-as-a-fixed-message-naming-the-fields.md)
- [`jira.py`](../../src/privacyfence/connectors/jira.py), [`jira_client.py`](../../src/privacyfence/jira_client.py)
