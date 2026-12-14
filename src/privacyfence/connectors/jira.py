"""Jira connector."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from ..atlassian_users import display_markup, markup_mention_ids
from ..audit_log import AuditEntry, current_week, get_audit_logger
from ..connector import Connector, ToolParam, ToolSpec
from ..gate import current_reason, gated_call
from ..download_staging import get_download_staging_store
from ..jira_client import JiraAttachment, JiraClient, JiraClientError, JiraFieldProblemError, _text_to_adf
from ..org_mode import DownloadDeliveryConfig, base64_length
from ..preview_dates import format_preview_datetime
from ..principal import current_principal
from ..text_extraction import extract_text, is_prefetch_worthy, preview_blocks_for
from .. import export_files, local_files

logger = logging.getLogger(__name__)

# Cap on how big an attachment we'll fetch pre-approval -- for a preview
# (images) or a PII scan (text/PDF/DOCX/PPTX). Same reasoning and value as
# confluence.py's: the gate has to fully fetch the attachment to do either
# (no partial-fetch API), so this bounds how much we pull down before the
# human has decided anything.
_ATTACHMENT_PREFETCH_MAX_BYTES = 5_000_000


# Built-in fields jira_update_issue has a dedicated, name-resolving parameter for.
_DEDICATED_FIELD_PARAMS = {
    "summary": "summary",
    "description": "description",
    "priority": "priority",
    "assignee": "assignee_account_id",
}


_PARENT_FIELD_NAMES = {"parent", "epic link", "parent link"}
_ISSUE_KEY_RE = re.compile(r"[A-Z][A-Z0-9_]+-[0-9]+")


def _parent_key(value: str, tool: str, issue_key: str = "") -> str:
    """The normalised parent issue key, or ``""`` when none was given."""
    key = value.strip().upper()
    if not key:
        return ""
    if not _ISSUE_KEY_RE.fullmatch(key):
        raise ValueError(
            f"{tool}: parent_key must be an issue key such as PROJ-123, "
            "from jira_search_issues (its key field)."
        )
    if key == issue_key.upper():
        raise ValueError(f"{tool}: an issue cannot be its own parent.")
    return key


def _parent_redirect(field_name: str) -> str:
    return (
        f"update_issue: custom_fields cannot set '{field_name}'; use the dedicated "
        "parent_key parameter instead, which sets the epic or parent in every project type."
    )


def _mention_id(node: dict[str, Any]) -> str:
    """The account id of an ADF ``mention`` node; a mention without a text id is refused."""
    attrs = node.get("attrs")
    account_id = attrs.get("id") if isinstance(attrs, dict) else None
    if not isinstance(account_id, str) or not account_id:
        raise _adf_error("contains a mention without an account id")
    return account_id


def _account_ids_in(value: Any) -> list[str]:
    """Every account id inside a custom field value, at any depth: dicts with
    an ``accountId`` key and ADF ``mention`` nodes (``attrs.id``)."""
    found: list[str] = []

    def add(account_id: Any) -> None:
        if not isinstance(account_id, str) or not account_id:
            raise ValueError("update_issue: custom_fields contains an invalid account id.")
        if account_id not in found:
            found.append(account_id)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "accountId" in node:
                add(node["accountId"])
            if node.get("type") == "mention":
                add(_mention_id(node))
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(value)
    return found


def _user_shape_error(field_name: str) -> ValueError:
    return ValueError(
        f"update_issue: '{field_name}' is a user field; give each person as "
        '{"accountId": "<id>"} or the bare account id (from jira_find_users), and a '
        "multi-user field as a list of those. "
        "Other keys such as id, name, key, displayName or emailAddress are not accepted."
    )


def _one_user(value: Any, field_name: str) -> dict[str, str]:
    """A person value for a user field: ``{"accountId": id}`` or a bare id, nothing else."""
    if isinstance(value, str) and value:
        return {"accountId": value}
    if isinstance(value, dict) and set(value) == {"accountId"}:
        return {"accountId": value["accountId"]}
    raise _user_shape_error(field_name)


def _normalise_user_value(kind: str, value: Any, field_name: str) -> Any:
    if kind == "user":
        return None if value is None else _one_user(value, field_name)
    if not isinstance(value, list):
        raise _user_shape_error(field_name)
    return [_one_user(item, field_name) for item in value]


def _display_value(node: Any, names: dict[str, str]) -> Any:
    """``node`` for the approval card: every person (accountId object or ADF mention) is
    replaced by the directory's name, the agent's own labels for people never show, and every
    other key and value is shown as written. Only an object that is nothing but a person
    collapses to ``@name``."""
    if isinstance(node, dict):
        if set(node) == {"accountId"}:
            return "@" + names[node["accountId"]]
        if node.get("type") == "mention":
            account_id = _mention_id(node)
            attrs = node["attrs"]
            if set(node) == {"type", "attrs"} and set(attrs) <= {"id", "text"}:
                return "@" + names[account_id]
            attrs = {
                k: "@" + names[account_id] if k in ("id", "text") else _display_value(v, names)
                for k, v in attrs.items()
            }
            return {
                k: attrs if k == "attrs" else "@" + names[v] if k == "accountId" else _display_value(v, names)
                for k, v in node.items()
            }
        return {
            k: "@" + names[v] if k == "accountId" else _display_value(v, names)
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [_display_value(v, names) for v in node]
    return node


def _with_directory_names(node: Any, names: dict[str, str]) -> Any:
    """Copy of ``node`` in which every ADF mention node carries the directory's name in
    ``attrs.text``, as ``_text_to_adf`` does for descriptions and comments (ADR 0118)."""
    if isinstance(node, dict):
        out = {k: _with_directory_names(v, names) for k, v in node.items()}
        if node.get("type") == "mention":
            out["attrs"] = {**out["attrs"], "text": "@" + names[_mention_id(node)]}
        return out
    if isinstance(node, list):
        return [_with_directory_names(v, names) for v in node]
    return node


# ADF node and mark types the approval card can show completely (ADR 0118). Anything else in a
# rich-text custom field is refused: the card must show what is written, not part of it.
_ADF_TEXT_BLOCKS = {"paragraph", "heading", "codeBlock", "caption", "taskItem", "decisionItem"}
_ADF_CONTAINERS = {
    "doc", "blockquote", "bulletList", "orderedList", "listItem", "table", "tableRow",
    "tableCell", "tableHeader", "panel", "expand", "nestedExpand", "mediaSingle", "mediaGroup",
    "taskList", "decisionList",
}
_ADF_LEAVES = {"emoji", "status", "date", "inlineCard", "blockCard", "embedCard", "media", "mediaInline"}
_ADF_INLINE = {"text", "hardBreak", "mention"}
_ADF_NODE_TYPES = _ADF_TEXT_BLOCKS | _ADF_CONTAINERS | _ADF_LEAVES | _ADF_INLINE | {"rule"}
_ADF_NODE_KEYS = {"type", "attrs", "content", "text", "marks", "version"}
_ADF_MARKS = {
    "strong", "em", "code", "strike", "underline", "subsup", "textColor", "backgroundColor",
    "link", "alignment", "indentation", "breakout", "border",
}


def _adf_error(problem: str) -> ValueError:
    return ValueError(
        f"update_issue: a rich-text custom field {problem}; it cannot be shown completely "
        "on the approval card, so it is refused."
    )


def _adf_value(value: Any) -> str:
    if isinstance(value, str) and value and not re.search(r'[\s"\[\]]', value):
        return value
    return json.dumps(value, ensure_ascii=False)


def _adf_note(attrs: dict[str, Any], skip: set[str], names: dict[str, str]) -> str:
    # Attribute values are shown as they are sent: a mention nested in one carries the
    # directory's name, never the agent's label.
    return " ".join(
        f"{k}={_adf_value(_with_directory_names(v, names))}" for k, v in attrs.items() if k not in skip
    )


def _adf_apply_marks(text: str, marks: Any, names: dict[str, str]) -> str:
    if not isinstance(marks, list):
        raise _adf_error("has marks that are not a list")
    for mark in marks:
        kind = mark.get("type") if isinstance(mark, dict) else None
        attrs = mark.get("attrs", {}) if isinstance(mark, dict) else None
        if kind not in _ADF_MARKS or set(mark) - {"type", "attrs"} or not isinstance(attrs, dict):
            raise _adf_error(f"contains the mark {kind!r}")
        if kind == "link":
            if not isinstance(attrs.get("href"), str):
                raise _adf_error("contains a link without a text href")
            note = _adf_note(attrs, {"href"}, names)
            text = f"{text} ({attrs['href']})" + (f" [link {note}]" if note else "")
        elif attrs:
            text = f"{text} [{kind} {_adf_note(attrs, set(), names)}]"
    return text


def _render_adf(node: Any, names: dict[str, str]) -> str:
    """Approval-card text for a rich-text custom field: every written character, link target,
    card URL and identifying attribute, with mentions as the directory's name. Raises
    ValueError for any node or mark type that is not on the allowlist above."""
    kind = node.get("type") if isinstance(node, dict) else None
    if kind not in _ADF_NODE_TYPES:
        raise _adf_error(f"contains the node type {kind!r}")
    attrs, content = node.get("attrs", {}), node.get("content", [])
    if (
        set(node) - _ADF_NODE_KEYS
        or not isinstance(attrs, dict) or not isinstance(content, list)
        or (content and kind not in _ADF_CONTAINERS | _ADF_TEXT_BLOCKS)
        or ("text" in node and (kind != "text" or not isinstance(node["text"], str)))
        or (kind == "text" and "text" not in node)
        or ("version" in node and kind != "doc")
    ):
        raise _adf_error(f"contains a malformed {kind!r} node")
    children = [_render_adf(child, names) for child in content]
    skip: set[str] = set()
    if kind == "text":
        body = node["text"]
    elif kind == "hardBreak":
        body = "\n"
    elif kind == "rule":
        body = "---"
    elif kind == "mention":
        body, skip = "@" + names[_mention_id(node)], {"id", "text"}
    elif kind in _ADF_LEAVES:
        note = _adf_note(attrs, set(), names)
        body, skip = f"[{kind}{' ' + note if note else ''}]", set(attrs)
    elif kind == "bulletList":
        body = "\n".join(f"- {c}" for c in children)
    elif kind == "orderedList":
        body = "\n".join(f"{i}. {c}" for i, c in enumerate(children, 1))
    elif kind == "tableRow":
        body = " | ".join(children)
    elif kind in _ADF_TEXT_BLOCKS:
        body = "".join(children)
    else:
        body = "\n".join(children)
    note = _adf_note(attrs, skip, names)
    if note:
        body = f"{body} [{kind} {note}]" if kind in _ADF_INLINE else f"[{kind} {note}]\n{body}"
    return _adf_apply_marks(body, node.get("marks", []), names)


def _shown(item: Any, display_attr: str, plain_attr: str) -> str:
    shown = getattr(item, display_attr, None)
    return (getattr(item, plain_attr, "") or "") if shown is None else shown


def _parse_json_object(value: str) -> dict[str, Any] | None:
    """Parse a JSON object tool argument, or None if empty/invalid."""
    if not value or not value.strip():
        return None
    try:
        parsed = json.loads(value)
    except (json.JSONDecodeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


MAX_EXTRA_FIELDS = 20


_EXPORT_COLUMNS = [
    "key", "summary", "status", "issue_type", "priority", "assignee", "reporter",
    "labels", "created", "updated", "url",
]


# The project-scope matcher reads .key from raw_data; an export's raw_data carries the keys and
# no field value (ADR 0155).
@dataclass(frozen=True)
class _ExportedIssue:
    key: str


def _parse_field_refs(value: str, tool: str, *, required: bool) -> list[str]:
    """The field names, ids or JQL ids of a ``fields`` tool argument (a JSON array of strings)."""
    none_error = ValueError(
        f"{tool}: fields must name at least one field; use jira_search_issues for the standard fields."
    )
    if not value or not value.strip():
        if required:
            raise none_error
        return []
    try:
        parsed = json.loads(value)
    except (json.JSONDecodeError, ValueError):
        parsed = None
    if not isinstance(parsed, list) or not all(isinstance(v, str) for v in parsed):
        raise ValueError(
            f'{tool}: fields must be a JSON array of field names, e.g. ["Story Points", "Sprint"].'
        )
    if not parsed:
        if required:
            raise none_error
        return []
    if len(parsed) > MAX_EXTRA_FIELDS:
        raise ValueError(f"{tool}: fields can name at most {MAX_EXTRA_FIELDS} fields.")
    return parsed


def _field_cell(value: Any) -> str:
    """A simplified field value as one table cell."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ", ".join(_field_cell(v) for v in value)
    if isinstance(value, (bool, dict)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


_DELIVERY_SENTENCE = (
    "The file is delivered as a one-time download_url in the result (or inline when small): fetch "
    "that address directly, no auth header needed."
)


class JiraFieldError(RuntimeError):
    """A Jira field problem the AI client may see: the text is ``JiraFieldProblemError.public_text``,
    written by jira_client.py from the agent's own field reference, the site's field list and the
    identifier-shaped keys of Jira's per-field errors, never Jira's error values or messages. A named RuntimeError subclass so safe_errors.public_message() passes it
    (ADR 0106, ADR 0343)."""


class JiraAttachmentChoiceError(RuntimeError):
    """A refused attachment choice the AI client may see: its text holds only the agent's own file
    name and Jira's attachment ids, dates and sizes, so the agent can pass the right attachment_id.
    A named RuntimeError subclass so safe_errors.public_message() passes it (ADR 0106, ADR 0343)."""


class JiraConnector(Connector):
    def __init__(self, client: JiraClient) -> None:
        self._jira = client
        self.my_email: str = ""
        self.my_account_id: str = ""
        self.download_config: DownloadDeliveryConfig | None = None
        self.download_base_url: str = ""

    @property
    def client(self) -> JiraClient:
        return self._jira

    @property
    def name(self) -> str:
        return "jira"

    def tool_specs(self) -> list[ToolSpec]:
        return export_files.visible_specs(self._all_tool_specs(), self.download_config)

    def _all_tool_specs(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                name="jira_list_projects",
                description=(
                    "List Jira projects accessible to the user (key, name, type, lead). "
                    "Returns a list of {key, name, project_type, description, lead}, at most "
                    "max_results (default 50, capped at 500), in the API's order. Use the "
                    "key as project_key in jira_create_issue, or in a JQL query for "
                    "jira_search_issues. Auto-approved."
                ),
                params=[
                    ToolParam("max_results", "int", required=False, default=50,
                              description="Maximum number of projects to return. Default 50, capped at 500."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_search_issues",
                description=(
                    "Search Jira issues using JQL. Returns summary info for matching issues, "
                    "as a list of {key, summary, status, issue_type, priority, assignee, "
                    "reporter, labels, created, updated, url} with description left empty, "
                    "at most max_results (default 20, capped at 500), "
                    "in the order the JQL gives. Use jira_get_issue instead for one issue's "
                    "description and comments. Auto-approved."
                ),
                params=[
                    ToolParam("jql", "str",
                              description="A JQL query, e.g. \"project = MYPROJ AND status = 'In Progress' "
                                          "ORDER BY updated DESC\". Must not be empty."),
                    ToolParam("max_results", "int", required=False, default=20,
                              description="Maximum number of issues to return. Default 20, capped at 500."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_search_issues_with_fields",
                description=(
                    "Search Jira issues using JQL and add extra fields to each one: custom fields such as Story "
                    "Points or Sprint, or built-in ones such as due date or fix versions. Returns the list "
                    "jira_search_issues returns, each issue with an added fields object mapping each requested "
                    "field's Jira name to its value (people as display names, options and statuses as their names, "
                    "rich text as plain text with mentions as @[Name](accountId), an empty field as null), at most "
                    "max_results (default 20, capped at 100), in the order the JQL gives. Find field names with "
                    "jira_list_fields. Use jira_search_issues instead when its standard fields are enough: it needs "
                    "no approval. Requires user approval."
                ),
                params=[
                    ToolParam("jql", "str",
                              description="A JQL query, e.g. \"project = MYPROJ AND status = 'In Progress' "
                                          "ORDER BY updated DESC\". Must not be empty."),
                    ToolParam("fields", "str",
                              description="JSON array of the fields to add, by the name shown in Jira "
                                          "(case-insensitive), by id (customfield_10016, duedate) or by JQL id "
                                          "(cf[10016]), e.g. [\"Story Points\", \"Sprint\"]. 1 to 20 fields; "
                                          "jira_list_fields lists them."),
                    ToolParam("max_results", "int", required=False, default=20,
                              description="Maximum number of issues to return. Default 20, capped at 100."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_export_issues",
                description=(
                    "Export every issue a JQL query matches, up to 10,000, as a CSV or JSON file, in "
                    "one approval. Columns: key, summary, status, issue_type, "
                    "priority, assignee, reporter, labels, created, updated, url, then the requested "
                    "extra fields. Returns {rows, columns, sha256, name, size_bytes, delivery, download_url}, "
                    "never the issues. A query matching no issue writes no file and returns rows 0. "
                    + _DELIVERY_SENTENCE + " Requires user approval."
                ),
                params=[
                    ToolParam("jql", "str", description="JQL query selecting the issues to export."),
                    ToolParam("fields", "str", required=False, default="",
                              description="Optional JSON array of up to 20 extra fields by name, id or "
                                          'cf[N], such as ["Story Points", "duedate"]; each becomes a '
                                          "column after the standard ones."),
                    ToolParam("file_name", "str", required=False, default="",
                              description="File name ending in .csv or .json, which picks the format. "
                                          "Empty means jira-issues.csv."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_get_issue",
                description=(
                    "Fetch full details of a Jira issue by key (e.g. PROJ-123), "
                    "including description and comments. Returns the issue as {key, summary, "
                    "status, issue_type, priority, assignee, reporter, description, labels, "
                    "created, updated, url, comments: a list of {id, author, body, created, "
                    "updated}}; with fields, it also has a fields object mapping each requested field's Jira name "
                    "to its value, as jira_search_issues_with_fields returns it. Use jira_search_issues instead to "
                    "find issues without reading them in full. Mentions appear as @[Name](accountId). Requires user "
                    "approval."
                ),
                params=[
                    ToolParam("issue_key", "str",
                              description="Key of the issue, e.g. PROJ-123, from jira_search_issues "
                                          "(its key field)."),
                    ToolParam("fields", "str", required=False, default="",
                              description="Optional JSON array of extra fields to return, as in "
                                          "jira_search_issues_with_fields, e.g. [\"Story Points\"], or "
                                          "[\"Attachment\"] to list the issue's attachments. "
                                          "Empty returns only the standard fields."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_download_attachment",
                description=(
                    "Download a Jira issue attachment's content. Find attachments with jira_get_issue and "
                    "fields [\"Attachment\"]; identify the attachment by the name it returns. Returns "
                    "{delivery: 'inline', name, mime_type, size_bytes, content_base64} for a small attachment, "
                    "or {delivery: 'link', name, size_bytes, download_url, expires_at, note} for a larger one: "
                    "a one-time link to fetch and save. Requires user approval."
                ),
                params=[
                    ToolParam("issue_key", "str",
                              description="Key of the issue, e.g. PROJ-123, from jira_search_issues "
                                          "(its key field)."),
                    ToolParam("attachment_name", "str",
                              description="Exact file name of the attachment, as jira_get_issue returns it "
                                          "in the name field of the Attachment field."),
                    ToolParam("attachment_id", "str", required=False, default="",
                              description="Id of the attachment, from the id field of the Attachment field. "
                                          "Only needed when two attachments have the same name."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_get_transitions",
                description=(
                    "List the status transitions available for a Jira issue right now (name and "
                    "target status), given its current workflow state. Use before "
                    "jira_transition_issue to see what transition names are valid. Returns a "
                    "list of {id, name, to_status}; pass a name to jira_transition_issue. "
                    "Auto-approved."
                ),
                params=[
                    ToolParam("issue_key", "str",
                              description="Key of the issue, e.g. PROJ-123, from jira_search_issues "
                                          "(its key field)."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_list_fields",
                description=(
                    "List the Jira site's fields, built-in and custom, with the id and JQL names behind each "
                    "display name. Returns a list of {id, name, custom, type, jql_names}, sorted by name, at most "
                    "max_results (default 50, capped at 200). Pass a name in the fields parameter of "
                    "jira_search_issues_with_fields or jira_get_issue; in a JQL query for jira_search_issues use one "
                    "of jql_names, e.g. cf[10016] > 3 or \"Story Points\" > 3. Auto-approved."
                ),
                params=[
                    ToolParam("query", "str", required=False, default="",
                              description="Part of a field name or id, case-insensitive, e.g. 'story' or "
                                          "'customfield_100'. Empty lists every field."),
                    ToolParam("custom_only", "bool", required=False, default=False,
                              description="True to list only custom fields. Default false lists built-in fields too."),
                    ToolParam("max_results", "int", required=False, default=50,
                              description="Maximum number of fields to return. Default 50, capped at 200."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_find_users",
                description=(
                    "Find Atlassian users by name or email and return their account ids. "
                    "Returns a list of {account_id, display_name, active, account_type}, "
                    "at most max_results entries; email addresses are never returned. "
                    "Auto-approved -- mention someone in a comment or description by writing "
                    "@[Name](accountId), or assign an issue with assignee_account_id. "
                    "Use jira_search_issues instead to find issues, not people."
                ),
                params=[
                    ToolParam("query", "str",
                              description="Part of a person's name or email address, e.g. 'jane' or "
                                          "'jane@example.com'. Must not be empty."),
                    ToolParam("max_results", "int", required=False, default=10,
                              description="Most users to return, 1 to 50. Defaults to 10."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
                read_only=True,
            ),
            ToolSpec(
                name="jira_refresh_user_cache",
                description=(
                    "Re-fetch the names of every Atlassian account id PrivacyFence has cached. "
                    "Auto-approved -- use this when a renamed or newly added person shows up "
                    "wrong; cached names otherwise refresh on their own after 7 days. "
                    "Returns {cached_users: n}, the number of account ids re-fetched. Use "
                    "jira_find_users instead to look up someone by name."
                ),
                params=[ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?")],
                read_only=True,
            ),
            ToolSpec(
                name="jira_create_issue",
                description=(
                    "Create a new Jira issue. Returns the created issue, with its new key, in "
                    "the same shape jira_get_issue returns minus comments. Get project_key "
                    "from jira_list_projects. Pass parent_key to create it under an epic or as a "
                    "subtask. Requires user approval."
                ),
                params=[
                    ToolParam("project_key", "str",
                              description="Key of the project to create the issue in, e.g. MYPROJ, "
                                          "from jira_list_projects (its key field)."),
                    ToolParam("summary", "str", description="One-line title of the issue. Must not be empty."),
                    ToolParam("issue_type", "str", required=False, default="Task",
                              description="Name of the issue type, e.g. 'Task', 'Bug' or 'Story'; it "
                                          "must exist in the project. Default 'Task'."),
                    ToolParam("description", "str", required=False, default="",
                              description="Plain-text description of the issue. Empty means no description."),
                    ToolParam("priority", "str", required=False, default="",
                              description="Name of the priority, e.g. 'High', 'Medium' or 'Low'. Empty "
                                          "uses the project's default priority."),
                    ToolParam("assignee_account_id", "str", required=False, default="",
                              description="Atlassian account id to assign the issue to, from "
                                          "jira_find_users (its account_id field). Empty assigns "
                                          "nobody."),
                    ToolParam("parent_key", "str", required=False, default="",
                              description="Key of the issue to create this one under: the epic of a "
                                          "story or task, or the parent of a subtask, e.g. PROJ-12, "
                                          "from jira_search_issues (its key field). The same "
                                          "parameter works in every project type. Empty creates the "
                                          "issue with no parent."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
            ),
            ToolSpec(
                name="jira_add_comment",
                description=(
                    "Add a comment to an existing Jira issue. Returns the new comment as {id, "
                    "author, body, created, updated}. Use jira_update_issue instead to change "
                    "the issue's own fields. Requires user approval."
                ),
                params=[
                    ToolParam("issue_key", "str",
                              description="Key of the issue, e.g. PROJ-123, from jira_search_issues "
                                          "(its key field)."),
                    ToolParam("body", "str",
                              description="Comment text, plain text (not Jira markup). Must not be empty. Mention "
                                          "someone with @[Name](accountId), the id from jira_find_users."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
            ),
            ToolSpec(
                name="jira_update_issue",
                description=(
                    "Update fields on an existing Jira issue (summary, description, priority, "
                    "parent, and/or custom fields). Only the fields you pass non-empty change, and at "
                    "least one is required. Returns the updated issue in the same shape "
                    "jira_get_issue returns minus comments. Use jira_transition_issue instead "
                    "to change its status. Pass assignee_account_id to reassign it. "
                    "Read the parent back with jira_get_issue and fields [\"Parent\"]. "
                    "Requires user approval."
                ),
                params=[
                    ToolParam("issue_key", "str",
                              description="Key of the issue, e.g. PROJ-123, from jira_search_issues "
                                          "(its key field)."),
                    ToolParam("summary", "str", required=False, default="",
                              description="New one-line summary. Empty leaves the summary unchanged."),
                    ToolParam("description", "str", required=False, default="",
                              description="New plain-text description, replacing the current one. Empty "
                                          "leaves the description unchanged."),
                    ToolParam("priority", "str", required=False, default="",
                              description="New priority name, e.g. 'High', 'Medium' or 'Low'. Empty "
                                          "leaves the priority unchanged."),
                    ToolParam("assignee_account_id", "str", required=False, default="",
                              description="Atlassian account id to assign the issue to, from "
                                          "jira_find_users (its account_id field). Empty leaves the "
                                          "assignee unchanged or unset."),
                    ToolParam("parent_key", "str", required=False, default="",
                              description="Key of the issue to move this one under: its epic or "
                                          "parent, e.g. PROJ-12, from jira_search_issues (its key "
                                          "field). Empty leaves the parent unchanged; removing a "
                                          "parent is not supported, do that in Jira."),
                    ToolParam("custom_fields", "str", required=False, default="",
                              description=(
                                  "JSON object mapping Jira custom fields to new values. Name each "
                                  "field by its display name as seen in the Jira UI or by its id from "
                                  "jira_list_fields (customfield_NNNNN), e.g. {\"Story Points\": 5, "
                                  "\"customfield_10043\": \"As a user, I want…\"}. A Paragraph "
                                  "(multi-line text) field takes plain text, each line becoming a "
                                  "paragraph, with @[Name](accountId) for a mention. Empty changes no "
                                  "custom fields. Parent, Epic Link and Parent Link cannot be set "
                                  "here: use parent_key."
                              )),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
            ),
            ToolSpec(
                name="jira_transition_issue",
                description=(
                    "Move a Jira issue to a new status by transition name (e.g. \"Done\", "
                    "\"In Progress\") — call jira_get_transitions first to see what's valid from "
                    "the issue's current status. Returns the issue after the move, in the same "
                    "shape jira_get_issue returns minus comments; errors, listing the valid "
                    "names, if the name is not available. Requires user approval."
                ),
                params=[
                    ToolParam("issue_key", "str",
                              description="Key of the issue, e.g. PROJ-123, from jira_search_issues "
                                          "(its key field)."),
                    ToolParam("transition_name", "str",
                              description="Name of the transition to apply, e.g. 'Done' or 'In Progress', "
                                          "as jira_get_transitions returns it in name (case-insensitive)."),
                    ToolParam("reason", "str", required=True, description="One sentence: why are you calling this tool right now?"),
                ],
            ),
        ]

    async def call(self, tool: str, args: dict[str, Any]) -> Any:
        export_files.refuse_if_exports_off(tool, self.download_config)
        if tool == "jira_list_projects":
            return await self._list_projects(**args)
        if tool == "jira_search_issues":
            return await self._search_issues(**args)
        if tool == "jira_search_issues_with_fields":
            return await self._search_issues_with_fields(**args)
        if tool == "jira_export_issues":
            return await self._export_issues(**args)
        if tool == "jira_get_issue":
            return await self._get_issue(**args)
        if tool == "jira_download_attachment":
            return await self._download_attachment(**args)
        if tool == "jira_get_transitions":
            return await self._get_transitions(**args)
        if tool == "jira_list_fields":
            return await self._list_fields(**args)
        if tool == "jira_find_users":
            return await self._find_users(**args)
        if tool == "jira_refresh_user_cache":
            return await self._refresh_user_cache(**args)
        if tool == "jira_create_issue":
            return await self._create_issue(**args)
        if tool == "jira_add_comment":
            return await self._add_comment(**args)
        if tool == "jira_update_issue":
            return await self._update_issue(**args)
        if tool == "jira_transition_issue":
            return await self._transition_issue(**args)
        raise ValueError(f"Unknown Jira tool: {tool!r}")

    # ------------------------------------------------------------------ #
    # Auto
    # ------------------------------------------------------------------ #

    async def _list_projects(self, max_results: int = 50) -> Any:
        t0 = time.time()
        projects = await self._fetch(self._jira.list_projects, max_results)
        data = [asdict(p) for p in projects]
        self._auto_audit("jira_list_projects", "List Jira Projects",
                         f"List projects (max {max_results})", f"{len(projects)} project(s)", t0)
        return data

    async def _search_issues(self, jql: str, max_results: int = 20) -> Any:
        t0 = time.time()
        issues = await self._fetch(self._jira.search_issues, jql, max_results)
        data = [asdict(i) for i in issues]
        self._auto_audit("jira_search_issues", "Search Jira Issues",
                         f"Search: {jql[:80]}", f"{len(issues)} issue(s)", t0)
        return data

    async def _get_transitions(self, issue_key: str) -> Any:
        t0 = time.time()
        transitions = await self._fetch(self._jira.get_transitions, issue_key)
        data = [asdict(t) for t in transitions]
        self._auto_audit("jira_get_transitions", "List Jira Transitions",
                         f"List transitions: {issue_key}", f"{len(transitions)} transition(s)", t0)
        return data

    async def _list_fields(self, query: str = "", custom_only: bool = False, max_results: int = 50) -> Any:
        t0 = time.time()
        fields = await self._fetch(self._jira.list_fields, query, custom_only, max_results)
        data = [asdict(f) for f in fields]
        self._auto_audit("jira_list_fields", "List Jira Fields",
                         "List fields", f"{len(fields)} field(s)", t0)
        return data

    async def _find_users(self, query: str, max_results: int = 10) -> Any:
        t0 = time.time()
        users = await self._fetch(self._jira.find_users, query, max_results)
        data = [asdict(u) for u in users]
        self._auto_audit("jira_find_users", "Find Jira Users",
                         "Find users", f"{len(users)} user(s)", t0)
        return data

    async def _refresh_user_cache(self) -> Any:
        t0 = time.time()
        count = await self._fetch(self._jira.refresh_user_cache)
        self._auto_audit("jira_refresh_user_cache", "Refresh Atlassian User Cache",
                         "Refresh Atlassian user cache", f"{count} user(s)", t0)
        return {"cached_users": count}

    # ------------------------------------------------------------------ #
    # Review gate (reads)
    # ------------------------------------------------------------------ #

    async def _search_issues_with_fields(self, jql: str, fields: str, max_results: int = 20) -> Any:
        refs = _parse_field_refs(fields, "jira_search_issues_with_fields", required=True)
        max_results = max(1, min(max_results, 100))
        wanted = await self._fetch(self._jira.resolve_fields, refs)
        names = JiraClient.extra_field_keys(wanted)
        issues = await self._fetch(self._jira.search_issues, jql, max_results, refs)
        result = [{**asdict(i), "fields": i.extra_fields or {}} for i in issues]
        rows = [[i.key, i.summary, *(_field_cell((i.extra_fields or {}).get(n)) for n in names)]
                for i in issues]
        return await gated_call(
            connector=self.name,
            tool="jira_search_issues_with_fields",
            tool_name="Search Jira Issues with Fields",
            summary=f"Search: {jql[:80]}",
            sender="Jira",
            raw_data=issues,
            filtered_data=result,
            gate="review",
            preview={"JQL": jql, "Fields": ", ".join(names)},
            new_info={"Results": str(len(issues)), "Field values": f"{', '.join(names)} for each issue"},
            details_text="\n".join(
                f"{r[0]} — {r[1]}: " + "; ".join(f"{n}: {c}" for n, c in zip(names, r[2:], strict=True))
                for r in rows
            ) or "(no matches)",
            pii_scan_text="\n".join(" ".join(r[2:]) for r in rows),
            preview_tables=[{"headers": ["Key", "Summary", *names], "rows": rows}] if issues else [],
            table_only=True,
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args={"jql": jql, "fields": fields},
        )

    async def _export_issues(
        self, jql: str, fields: str = "", file_name: str = "",
    ) -> Any:
        t0 = time.time()
        refs = _parse_field_refs(fields, "jira_export_issues", required=False)
        file_name, fmt = export_files.export_file_name(file_name, "jira-issues")
        export_files.refuse_org_without_staging(
            "jira_export_issues",
            (self.download_config or DownloadDeliveryConfig()).allow_disk_staging,
            "jira_search_issues_with_fields",
        )
        wanted = await self._fetch(self._jira.resolve_fields, refs) if refs else []
        names = JiraClient.extra_field_keys(wanted)
        issues = await self._fetch(self._jira.export_issues, jql, refs or None)
        columns = [*_EXPORT_COLUMNS, *names]
        if not issues:
            self._auto_audit("jira_export_issues", "Export Jira Issues",
                             f"Export: {jql[:80]}", "0 issue(s)", t0)
            return {
                "rows": 0, "columns": columns, "sha256": None, "delivery": "none",
                "note": "No issue matches this JQL, so no file was written.",
            }
        rows = [
            [i.key, i.summary, i.status, i.issue_type, i.priority, i.assignee, i.reporter,
             i.labels, i.created, i.updated, i.url, *((i.extra_fields or {}).get(n) for n in names)]
            for i in issues
        ]
        data = await asyncio.to_thread(export_files.render, columns, rows, fmt, spreadsheet_safe=True)
        sha256 = hashlib.sha256(data).hexdigest()
        local_files.check_delivery_size(len(data))
        saved_to = export_files.ORG_SAVED_TO
        preview = {"JQL": jql, "Fields": ", ".join(names) or "standard fields only"}
        await gated_call(
            connector=self.name,
            tool="jira_export_issues",
            tool_name="Export Jira Issues",
            summary=f"Export: {jql[:80]}",
            sender="Jira",
            raw_data=[_ExportedIssue(i.key) for i in issues],
            filtered_data=None,
            gate="review",
            preview=preview,
            preview_tables=[export_files.sample_table(columns, rows)],
            pii_scan_text=export_files.scan_text(data),
            new_info={
                "Rows": f"{len(rows):,}",
                "Columns": str(len(columns)),
                "Content returned to {agent}": (
                    "None in the tool result: the rows are written to the file below, where "
                    "{agent} can open it"
                ),
                "Saved to": saved_to,
            },
            details_text=export_files.card_details(preview, len(rows), columns, saved_to, sha256),
            delivery="staged_link",
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args={
                "jql": jql, "fields": fields,
                "file_name": file_name, "sha256": sha256,
            },
        )
        delivered = local_files.deliver_export(
            file_name, data, export_files.MIME_TYPES[fmt],
            download_config=self.download_config,
            download_base_url=self.download_base_url,
        )
        return export_files.export_summary(columns, rows, sha256, delivered)

    async def _get_issue(self, issue_key: str, fields: str = "") -> Any:
        refs = _parse_field_refs(fields, "jira_get_issue", required=False)
        if refs:
            issue = await self._fetch(self._jira.get_issue, issue_key, refs)
        else:
            issue = await self._fetch(self._jira.get_issue, issue_key)
        comments = await self._fetch(self._jira.get_issue_comments, issue_key)
        result = {**asdict(issue), "comments": [asdict(c) for c in comments]}
        # Project/Key/Summary/Status/Assignee are all known for free via
        # jira_search_issues; Description and Comments are only learned
        # once this call is approved -- jira_search_issues never returns
        # either. Neither has a fixed size (Description's length is
        # unbounded, Comments has no fixed count), so new_info gets one fixed
        # summary row for each rather than the literal text -- the real
        # content lives in the right-pane preview/details_text instead.
        preview = {
            "Project": getattr(issue, "project_name", "") or issue_key.split("-")[0],
            "Key": issue.key,
            "Summary": (issue.summary[:80] + "…") if len(issue.summary) > 80 else issue.summary,
            "Status": getattr(issue, "status", "") or "",
            "Assignee": getattr(issue, "assignee", "") or "(unassigned)",
        }
        new_info = {
            "Description": "Full description text",
            "Comments": "Author, created date, and body per comment",
        }
        # The preview shows mention nodes as @Name; text a person typed in the mention-markup
        # shape stays as written, as the agent receives it.
        description_text = _shown(issue, "display_description", "description")
        comment_bodies = [_shown(c, "display_body", "body") for c in comments]
        details_parts = []
        if len(issue.summary) > 80:
            # Preview truncates the summary at 80 chars -- the untruncated
            # text is only reachable here.
            details_parts.append(f"Summary: {issue.summary}\n")
        details_parts.append(
            f"Reporter: {getattr(issue, 'reporter', '')}\n\n"
            f"Description:\n{description_text or '(none)'}"
        )
        # details_text/pii_scan_text stay a flat string -- kept for legacy
        # display and the PII scan's default fallback, unrelated to how v2
        # renders the same content (preview_blocks below).
        details = "".join(details_parts)
        pii_scan_text = (
            f"{description_text}\n\n" + "\n".join(comment_bodies)
        )
        # v2's right pane: Reporter/Summary as standalone labeled fields
        # (same font as a table header -- see approval_window_html.py's
        # _field_block_html), Description as a heading + paragraph, then
        # Comments as its own table -- interleaved via preview_blocks
        # rather than one flat text blob, so "Reporter"/"Description"
        # visually match "Author"/"Date"/"Comment" instead of looking like
        # plain unstyled prose.
        blocks = []
        if len(issue.summary) > 80:
            blocks.append({"type": "field", "label": "Summary", "value": issue.summary})
        blocks.append({"type": "field", "label": "Reporter", "value": getattr(issue, "reporter", "") or ""})
        blocks.append({"type": "heading", "label": "Description"})
        blocks.append({"type": "text", "text": description_text or "(none)"})
        args = {"issue_key": issue_key}
        if refs:
            extra = issue.extra_fields or {}
            result["fields"] = extra
            new_info["Requested fields"] = ", ".join(extra)
            blocks.append({
                "type": "table",
                "caption": "Requested fields",
                "headers": ["Field", "Value"],
                "rows": [[n, _field_cell(v)] for n, v in extra.items()],
            })
            pii_scan_text += "\n" + "\n".join(_field_cell(v) for v in extra.values())
            args = {"issue_key": issue_key, "fields": fields}
        if comments:
            blocks.append({
                "type": "table",
                "caption": f"Comments ({len(comments)})",
                "headers": ["Author", "Date", "Comment"],
                "rows": [
                    [
                        getattr(c, "author", "unknown"),
                        format_preview_datetime(getattr(c, "created", "")),
                        body,
                    ]
                    for c, body in zip(comments, comment_bodies, strict=True)
                ],
            })
        return await gated_call(
            connector=self.name,
            tool="jira_get_issue",
            tool_name="Read Jira Issue",
            summary=f"{issue.key}: {issue.summary[:60]}",
            sender=getattr(issue, "reporter", "") or getattr(issue, "assignee", "") or issue_key,
            raw_data={
                **result,
                "reporter_account_id": issue.reporter_account_id,
                "assignee_account_id": issue.assignee_account_id,
            },
            filtered_data=result,
            gate="review",
            preview=preview,
            new_info=new_info,
            details_text=details,
            pii_scan_text=pii_scan_text,
            preview_blocks=blocks,
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args=args,
        )

    # ------------------------------------------------------------------ #
    # Popup gate (writes)
    # ------------------------------------------------------------------ #

    async def _create_issue(
        self,
        project_key: str,
        summary: str,
        issue_type: str = "Task",
        description: str = "",
        priority: str = "",
        assignee_account_id: str = "",
        parent_key: str = "",
    ) -> Any:
        parent_key = _parent_key(parent_key, "create_issue")
        names = await self._resolve_write_accounts(description, [assignee_account_id])
        parent = await self._fetch(self._jira.get_issue, parent_key) if parent_key else None
        payload = {
            "project_key": project_key, "summary": summary,
            "issue_type": issue_type, "description": description, "priority": priority,
        }
        if assignee_account_id:
            payload["assignee_account_id"] = assignee_account_id
        if parent_key:
            payload["parent_key"] = parent_key
        preview = {"Project": project_key, "Type": issue_type, "Summary": summary}
        if priority:
            preview["Priority"] = priority
        if assignee_account_id:
            preview["Assignee"] = names[assignee_account_id]
        if parent is not None:
            preview["Parent"] = f"{parent.key} — {parent.summary[:80]}"
        if markup_mention_ids(description):
            preview["Mentions"] = ", ".join(names[i] for i in markup_mention_ids(description))
        shown_description = display_markup(description, names)
        # v2's right pane: a label-styled "Description" heading above the
        # body text, same treatment jira_get_issue's own Description
        # already gets (see approval_window_html.py's _field_block_html) --
        # instead of plain unstyled prose with no field name at all. Empty
        # when there's no description at all, same as get_issue's own
        # blocks list (build_preview_body_html falls back to details_text).
        blocks = []
        if description:
            blocks.append({"type": "heading", "label": "Description"})
            blocks.append({"type": "text", "text": shown_description})
        await gated_call(
            connector=self.name,
            tool="jira_create_issue",
            tool_name="Create Jira Issue",
            summary=f"Create {issue_type} in {project_key}: {summary[:60]}",
            sender=f"project={project_key}",
            raw_data=payload,
            filtered_data=None,
            gate="popup",
            preview=preview,
            details_text=shown_description,
            preview_blocks=blocks,
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args=payload,
        )
        issue = await self._fetch(
            self._jira.create_issue, project_key, summary, issue_type, description, priority,
            assignee_account_id, None, names, parent_key,
        )
        return asdict(issue)

    async def _add_comment(self, issue_key: str, body: str) -> Any:
        names = await self._resolve_write_accounts(body, [])
        issue = await self._fetch(self._jira.get_issue, issue_key)
        preview = {"Issue": f"{issue.key} — {issue.summary}"}
        if markup_mention_ids(body):
            preview["Mentions"] = ", ".join(names[i] for i in markup_mention_ids(body))
        shown_body = display_markup(body, names)
        await gated_call(
            connector=self.name,
            tool="jira_add_comment",
            tool_name="Add Jira Comment",
            summary=f"Comment on {issue_key}: {shown_body[:80]}",
            sender=f"issue={issue_key}",
            raw_data={"issue_key": issue_key, "body": body},
            filtered_data=None,
            gate="popup",
            preview=preview,
            details_text=shown_body,
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args={"issue_key": issue_key, "body": body},
        )
        comment = await self._fetch(self._jira.add_comment, issue_key, body, names)
        return asdict(comment)

    async def _update_issue(
        self,
        issue_key: str,
        summary: str = "",
        description: str = "",
        priority: str = "",
        assignee_account_id: str = "",
        custom_fields: str = "",
        parent_key: str = "",
    ) -> Any:
        parent_key = _parent_key(parent_key, "update_issue", issue_key)
        custom_updates = _parse_json_object(custom_fields)
        if custom_fields and custom_updates is None:
            raise ValueError(
                "update_issue: custom_fields must be a JSON object, e.g. {\"Story Points\": 5}"
            )
        # Field ids are resolved up front so a built-in field cannot ride in
        # through custom_fields, and so every account id inside a custom value
        # is resolved with the rest before the approval card (ADR 0118).
        resolved_custom: list[tuple[str, str, Any, list[str]]] = []  # name, id, sent value, people
        seen_field_ids: set[str] = set()
        for field_name, value in (custom_updates or {}).items():
            if field_name.strip().lower() in _PARENT_FIELD_NAMES:
                raise ValueError(_parent_redirect(field_name))
            field_id, coerced = await self._fetch(self._jira.resolve_custom_field, field_name, value)
            card_name = await self._fetch(self._jira.custom_field_name, field_name)
            kind = await self._fetch(self._jira.custom_field_kind, field_name)
            if kind == "parent":
                raise ValueError(_parent_redirect(field_name))
            if field_id in _DEDICATED_FIELD_PARAMS:
                raise ValueError(
                    f"update_issue: custom_fields cannot set '{field_name}'; "
                    f"use the dedicated {_DEDICATED_FIELD_PARAMS[field_id]} parameter instead."
                )
            if field_id in seen_field_ids:
                raise ValueError(f"update_issue: custom_fields sets '{field_name}' more than once.")
            seen_field_ids.add(field_id)
            if kind != "other":
                coerced = _normalise_user_value(kind, coerced, field_name)
            resolved_custom.append(
                (card_name, field_id, coerced, _account_ids_in(coerced))
            )
        custom_ids = [i for *_, ids in resolved_custom for i in ids]
        names = await self._resolve_write_accounts(description, [assignee_account_id, *custom_ids])
        issue = await self._fetch(self._jira.get_issue, issue_key)
        parent = await self._fetch(self._jira.get_issue, parent_key) if parent_key else None
        fields: dict[str, Any] = {}
        preview = {"Issue": f"{issue.key} — {issue.summary}"}
        if summary:
            fields["summary"] = summary
            preview["Summary"] = f"{issue.summary} → {summary}"
        if description:
            fields["description"] = _text_to_adf(description, names)
            preview["Description"] = "(updated — see below)"
            if markup_mention_ids(description):
                preview["Mentions"] = ", ".join(names[i] for i in markup_mention_ids(description))
        if priority:
            fields["priority"] = {"name": priority}
            preview["Priority"] = f"→ {priority}"
        if assignee_account_id:
            fields["assignee"] = {"accountId": assignee_account_id}
            preview["Assignee"] = f"→ {names[assignee_account_id]}"
        if parent is not None:
            fields["parent"] = {"key": parent_key}
            preview["Parent"] = f"→ {parent.key} — {parent.summary[:80]}"
        changed = [k for k in preview if k != "Issue"]
        written: list[str] = []
        sent_custom: dict[str, Any] = {}
        for field_name, field_id, coerced, ids in resolved_custom:
            sent_custom[field_id] = coerced
            fields[field_id] = _with_directory_names(coerced, names)
            row = f"{field_name} (field)"
            changed.append(field_name)
            if isinstance(coerced, dict) and coerced.get("type") == "doc":
                text = _render_adf(coerced, names)
                preview[row] = "→ (updated — see below)" + (f"; people: {', '.join(names[i] for i in ids)}" if ids else "")
                written.append(f"{field_name}:\n{text}")
            elif ids:
                named = _display_value(coerced, names)
                preview[row] = "→ " + (", ".join(map(str, named)) if isinstance(named, list) else str(named))
            else:
                preview[row] = f"→ {coerced}"
        if not fields:
            raise ValueError("update_issue: at least one field must be provided")
        if description:
            written.insert(0, display_markup(description, names) if not written else
                           f"description:\n{display_markup(description, names)}")
        if written:
            details_text = "\n\n".join(written)
        else:
            details_text = f"{', '.join(changed)} will be updated; description is unchanged."
        await gated_call(
            connector=self.name,
            tool="jira_update_issue",
            tool_name="Update Jira Issue",
            summary=f"Update {issue_key}: {', '.join(changed)}",
            sender=f"issue={issue_key}",
            raw_data={"issue_key": issue_key, "fields": {**fields, **sent_custom}},
            filtered_data=None,
            gate="popup",
            preview=preview,
            details_text=details_text,
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args={"issue_key": issue_key},
        )
        updated = await self._fetch(self._jira.update_issue, issue_key, fields)
        return asdict(updated)

    async def _transition_issue(self, issue_key: str, transition_name: str) -> Any:
        issue = await self._fetch(self._jira.get_issue, issue_key)
        preview = {
            "Issue": f"{issue.key} — {issue.summary}",
            "Status": f"{issue.status} → {transition_name}",
        }
        await gated_call(
            connector=self.name,
            tool="jira_transition_issue",
            tool_name="Transition Jira Issue",
            summary=f"Transition {issue_key}: {issue.status} → {transition_name}",
            sender=f"issue={issue_key}",
            raw_data={"issue_key": issue_key, "transition_name": transition_name},
            filtered_data=None,
            gate="popup",
            preview=preview,
            details_text="The status change above is the only change; no other fields are affected.",
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args={"issue_key": issue_key, "transition_name": transition_name},
        )
        updated = await self._fetch(self._jira.transition_issue, issue_key, transition_name)
        return asdict(updated)

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #

    async def _resolve_write_accounts(self, text: str, extra_ids: list[str]) -> dict[str, str]:
        """Directory names for every account id a write mentions or assigns.

        The approver is shown these names, never the agent's labels (ADR 0118);
        an id that cannot be resolved is refused before the approval card.
        """
        ids = list(dict.fromkeys(markup_mention_ids(text) + [i for i in extra_ids if i]))
        if not ids:
            return {}
        names = await self._fetch(self._jira.resolve_user_names, ids)
        missing = [i for i in ids if i not in names]
        if missing:
            raise ValueError(
                f"Unknown Atlassian account id(s): {', '.join(missing)}. "
                "Look the person up with jira_find_users and use their account_id."
            )
        return names

    async def _download_attachment(self, issue_key: str, attachment_name: str, attachment_id: str = "") -> Any:
        issue = await self._fetch(self._jira.get_issue, issue_key)
        attachments = await self._fetch(self._jira.get_issue_attachments, issue_key)
        matches = [
            a for a in attachments
            if a.name == attachment_name and (not attachment_id or a.id == attachment_id)
        ]
        if not matches:
            raise JiraAttachmentChoiceError(f"No attachment named {attachment_name!r} on {issue_key}")
        if len(matches) > 1:
            raise JiraAttachmentChoiceError(
                f"{issue_key} has {len(matches)} attachments named {attachment_name!r}; "
                "pass attachment_id, one of: "
                + "; ".join(f"{a.id} ({a.created}, {a.size_bytes:,} bytes)" for a in matches)
            )
        attachment = matches[0]
        cfg = self.download_config or DownloadDeliveryConfig()
        inline_approved = cfg.fits_inline(attachment.size_bytes, attachment.name, attachment.mime_type)
        delivery = "inline_base64" if inline_approved else "staged_link"
        preview = {
            "Issue": f"{issue.key} — {issue.summary[:80]}",
            "Attachment": attachment.name,
            "Type": attachment.mime_type,
            "Size": f"{attachment.size_bytes:,} bytes",
        }
        if attachment_id:
            preview["Attachment id"] = attachment.id
        if inline_approved:
            new_info = {
                "Content returned to {agent}": (
                    f"Yes — file bytes are included in the tool result (attachment is "
                    f"{attachment.size_bytes:,} bytes, {base64_length(attachment.size_bytes):,} once "
                    f"base64-encoded, within this org's {cfg.inline_max_bytes:,}-byte "
                    "inline-delivery limit)"
                ),
            }
        else:
            new_info = {
                "Content returned to {agent}": (
                    "None in the tool result: a one-time link is generated that {agent} can fetch and save"
                ),
            }
        details = "The attachment above will be delivered as described above."

        # Jira has no partial fetch: previewing or PII-scanning means fetching the attachment before
        # the human has decided anything (same tradeoff as confluence_download_attachment). Only for
        # types is_prefetch_worthy() recognises, under a size cap.
        preview_bytes = b""
        preview_mime_type = ""
        pii_scan_text = ""
        fetched_bytes: bytes | None = None
        if is_prefetch_worthy(attachment.mime_type) and 0 < attachment.size_bytes <= _ATTACHMENT_PREFETCH_MAX_BYTES:
            try:
                fetched_bytes = await self._fetch(self._jira.fetch_attachment_bytes, attachment.id)
            except RuntimeError:
                # best-effort preview/scan, not the download: fall back to a metadata-only preview
                pass
            else:
                if attachment.mime_type.startswith("image/"):
                    preview_bytes = fetched_bytes
                    preview_mime_type = attachment.mime_type
                pii_scan_text = await asyncio.to_thread(extract_text, fetched_bytes, attachment.mime_type)

        await gated_call(
            connector=self.name,
            tool="jira_download_attachment",
            tool_name="Download Jira Attachment",
            summary=f"Download attachment '{attachment.name}' from: {issue.key}: {issue.summary[:60]}",
            sender=issue.reporter or issue.assignee or issue_key,
            raw_data={
                **asdict(issue),
                "reporter_account_id": issue.reporter_account_id,
                "assignee_account_id": issue.assignee_account_id,
            },
            filtered_data=None,
            gate="review",
            preview=preview,
            new_info=new_info,
            details_text=details,
            pii_scan_text=pii_scan_text,
            preview_bytes=preview_bytes,
            preview_mime_type=preview_mime_type,
            preview_blocks=preview_blocks_for(details, pii_scan_text),
            my_email=self.my_email,
            my_account_id=self.my_account_id,
            args={"issue_key": issue_key, "attachment_name": attachment_name},
            delivery=delivery,
            content_reaches_result=inline_approved,
        )
        return await self._deliver_attachment(attachment, fetched_bytes, cfg, allow_inline=inline_approved)

    async def _deliver_attachment(
        self, attachment: JiraAttachment, fetched_bytes: bytes | None, cfg: DownloadDeliveryConfig,
        allow_inline: bool,
    ) -> Any:
        """Delivery once approval is granted; the estimate the gate was told about is binding (ADR 0341):
        an attachment approved as a link is never returned inline. ``fetched_bytes`` reuses the
        pre-approval prefetch when there was one."""
        if not cfg.allow_disk_staging and not (
            allow_inline and cfg.fits_inline(attachment.size_bytes, attachment.name, attachment.mime_type)
        ):
            raise RuntimeError(cfg.over_inline_limit_message("This attachment", attachment.size_bytes))

        data = fetched_bytes if fetched_bytes is not None else await self._fetch(
            self._jira.fetch_attachment_bytes, attachment.id,
        )
        size_bytes = len(data)

        if allow_inline:
            inline = cfg.inline_result(attachment.name, attachment.mime_type, data)
            if inline is not None:
                return inline

        if not cfg.allow_disk_staging:
            raise RuntimeError(cfg.over_inline_limit_message(f"\"{attachment.name}\"", size_bytes))

        token = await asyncio.to_thread(
            get_download_staging_store().stage, current_principal(), data, attachment.name, attachment.mime_type,
            ttl_seconds=cfg.link_ttl_seconds,
        )
        local_files.mark_staged_download()
        return cfg.link_result(attachment.name, size_bytes, f"{self.download_base_url}{cfg.staged_link_path(token)}")

    async def _fetch(self, func, *args) -> Any:
        try:
            return await asyncio.to_thread(func, *args)
        except JiraFieldProblemError as exc:
            logger.error("Jira fetch failed: %s", exc)
            raise JiraFieldError(exc.public_text) from exc
        except JiraClientError as exc:
            logger.error("Jira fetch failed: %s", exc)
            raise RuntimeError(str(exc)) from exc

    def _auto_audit(
        self, tool: str, tool_name: str, summary: str, sender: str, created_at: float
    ) -> None:
        try:
            get_audit_logger().record(AuditEntry(
                timestamp=datetime.now(timezone.utc).isoformat(),
                week=current_week(),
                request_id="",
                connector=self.name,
                tool=tool,
                tool_name=tool_name,
                summary=summary,
                sender=sender,
                decision="auto_accepted",
                auto_accept_rule="auto",
                latency_seconds=time.time() - created_at,
                claude_reason=current_reason(),
            ))
        except Exception as exc:
            logger.warning("Audit log write failed: %s", exc)
