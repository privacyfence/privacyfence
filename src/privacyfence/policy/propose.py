"""Rule proposals and the one writer.

The popup's **Always allow** button and the Settings page once described the same intent in the
same words and meant different things: the button created a rule for one operation key, a Settings
folder grant covered thirteen, and neither surface could say which it was, because they were built
out of different tables.

This module replaces those tables with one catalogue and one question -- *which scopes contain this
item?* -- answered by the selector registry (`policy/scopes.py`) itself:

* ``PROPOSABLE_SCOPES`` declares, once, each scope a surface may offer: its scope type, which
  **verbs** it can govern, and how to derive its value from the call under review. Which *operation
  keys* a (scope, verb) pair reaches is not declared -- it is derived from the tool registry, so
  adding a Drive write tool widens the folder scope's "update" verb automatically instead of needing
  a hand edit to every table built from a list of targets.
* A candidate is only proposed when the scope selector for it **confirms the item it was derived
  from** (``scopes.SCOPE_SELECTORS[...].matches(value, ctx)``). A popup can therefore never propose
  a rule that would not have accepted the very item it was proposed from -- the selectors are the
  oracle, not a second copy of their logic.
* ``rules_for_proposal`` (the popup's intent: one scope, the verb just gated, plus whichever
  widenings the user explicitly took) and ``rules_for_scope_group`` (Settings' intent: one scope, a
  set of verbs) both build their rule set out of the same ``_rules_from_pairs``. Given the same
  intent they produce byte-identical rules because it is the same function, which
  ``tests/unit/policy/test_propose.py`` asserts directly.

**Narrowest first, widening is explicit.** A proposal's own rule covers exactly the one operation
key that was just gated. Everything beyond that is a named ``Widening``: one per verb the same scope
can govern, ordered narrowest family first, each carrying exactly the ``(predicate, operation)``
pairs it adds. Taking every write-family widening on a ``drive.folder`` proposal reproduces the
sandbox-folder grant's fourteen operation keys exactly -- which is the point: the width a grant
always had is something the user is shown and chooses, rather than something one boolean hides.

**What the popup deliberately does not propose.** Several operation groups are configurable only
deliberately, from the Settings page or the bridge's ``privacyfence_propose_policy_change`` (see
``policy/catalogue.EXTRA_SCOPES``), never reactively off one gated call (ADR 0077):

* ``apps_script.read_content``/``write_content``/``read_execution_log`` are governed by
  ``apps_script.project``, a scope with no entry here.
* ``grist.read_records``/``add_records``/``update_records``/``create_table``/``add_columns``/
  ``import_csv``/``update_csv`` are
  governed by ``grist.document``, a scope with no entry here.
* ``miro.list_items``/``get_items``/``list_connectors``/``create_items``/``create_connectors``/
  ``update_items``/``update_board`` are governed by ``miro.board``, a scope with no entry here.
* ``slack.create_group_chat``'s subject is an audience, and no scope type measures one.
* ``gmail.create_filter``/``update_filter`` could only be scoped by "anything in Gmail", and an
  unconditional rule for an operation that can silently archive or forward mail indefinitely must be
  a considered choice with its width shown, not a one-click reaction to a popup.

Separately, a scope is told which operation keys it *cannot* address (``ProposableScope.excludes``)
where deriving over a shared verb would over-reach: ``calendar.out_of_office`` and
``calendar.working_location`` carry no ``calendar_id`` at all, so a ``calendar.calendar`` rule
naming them could never match, and such a rule is rejected rather than stored.

``gate.py``'s two "Always allow" call sites build their button/confirmation-dialog choices from
``proposals_for``/``rules_for_proposal`` directly and write the result through
``auto_accept.add_policy_v2_rules`` -- the same one-shape write path the Settings page and the MCP
bridge share.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
from typing import Any, Callable, Iterable

from ..auto_accept import ReviewContext, _domain_of, _file_from
from . import conditions, registry, scopes, store
from .engine import PolicyRule
from .registry import TOOL_REGISTRY, VERB_FAMILY, Verb, VerbFamily

# Returned by a ``value_of`` builder that cannot derive a value from this call -- distinct from a
# value that is legitimately ``None`` (every value-less scope, e.g. ``i_am_owner``, derives ``None``
# as a *real* value and lets its selector decide). Same job as
# ``auto_accept._NO_MATCH``/``_NO_SUGGESTION``, which is why there is one sentinel here and not two:
# the read and write suggestion paths were only ever separate because their tables were.
NO_VALUE: Any = object()

# An operation key's namespace is its connector, except for the two that ride Drive's own scopes:
# Sheets and Docs tools address a Drive file and are governed by a ``drive.folder`` rule (see
# ``resource_grants.DRIVE_FOLDER_READ_TARGETS``' own comment for why). This is the whole of the
# mapping -- every other namespace is its own connector.
_NAMESPACE_CONNECTOR: dict[str, str] = {"sheets": "drive", "docs": "drive"}


def connector_of_operation(operation: str) -> str:
    """The connector whose scopes can govern ``operation`` -- its namespace, or ``drive`` for the
    Sheets/Docs keys that address a Drive file."""
    namespace = operation.split(".", 1)[0]
    return _NAMESPACE_CONNECTOR.get(namespace, namespace)


ALL_OPERATIONS: frozenset[str] = frozenset(
    entry.operation for entry in TOOL_REGISTRY.values() if entry.operation is not None
)


def refresh_all_operations() -> None:
    """Rebind ``ALL_OPERATIONS`` from the current ``TOOL_REGISTRY`` (after upstream MCP tools are
    registered or removed, ADR 0285). Readers must go through the module attribute."""
    global ALL_OPERATIONS
    ALL_OPERATIONS = frozenset(
        entry.operation for entry in TOOL_REGISTRY.values() if entry.operation is not None
    )


# ── Value builders ──────────────────────────────────────────────────────────────────────────────
#
# One per scope whose rule carries a value. Each derives the value that would put *this* call's item
# in scope; the scope's own selector then confirms it (see ``_candidate_value``), so a builder never
# has to reproduce the selector's matching rules -- only find the field the selector will read.


def _no_value_needed(_ctx: ReviewContext) -> Any:
    """For a value-less scope (``i_am_owner``, ``dm_with_myself``, a condition scope): there is
    nothing to derive, and whether the scope applies is the selector's own question."""
    return None


def _folder_ids(ctx: ReviewContext) -> Any:
    """The folder(s) a Drive/Sheets/Docs item currently lives in -- what ``approved_folder`` and
    ``approved_sandbox_folder`` read."""
    parents = list(getattr(_file_from(ctx.raw_data), "parent_ids", []) or [])
    return parents or NO_VALUE


def _move_folder_ids(ctx: ReviewContext) -> Any:
    """Both ends of a move or a copy: the file's current folder(s) and ``destination_folder_id``. A
    rule for a move or a copy must name both, because ``move_within_approved_folders`` matches only when the source and
    the destination are in its set."""
    parents = _folder_ids(ctx)
    destination = ctx.args.get("destination_folder_id", "") or ""
    if parents is NO_VALUE or not destination:
        return NO_VALUE
    return sorted({*parents, destination})


def _args_values(name: str) -> Callable[[ReviewContext], Any]:
    """A single-entry list built from one call argument -- the shape every identity scope's value
    takes (a rule allows a *set* of resources; a proposal derived from one call names one of them)."""

    def build(ctx: ReviewContext) -> Any:
        value = ctx.args.get(name)
        return [value] if value else NO_VALUE

    return build


def _sender_domain(ctx: ReviewContext) -> Any:
    domain = _domain_of(getattr(ctx.raw_data, "sender", "") or "")
    return [domain] if domain else NO_VALUE


def _not_proposed(_ctx: ReviewContext) -> Any:
    """A card cannot pick which label of the message should matter, so this scope is configured deliberately and never proposed off one gated call."""
    return NO_VALUE


def _slack_channel(ctx: ReviewContext) -> Any:
    channel_id = ctx.args.get("channel_id", "") or ctx.args.get("channel", "") or ""
    return [channel_id] if channel_id else NO_VALUE


def _slack_result_channels(ctx: ReviewContext) -> Any:
    """Every channel present across a search's results -- ``approved_channel_all_results``' value.
    A search has no single ``channel_id`` argument to scope to, which is the whole reason that twin
    predicate exists; it is the ``search`` verb of the same ``slack.channel`` scope."""
    items = ctx.raw_data if isinstance(ctx.raw_data, list) else [ctx.raw_data]
    channel_ids = sorted({cid for item in items if (cid := getattr(item, "channel_id", None))})
    return channel_ids or NO_VALUE


def _telegram_chat(ctx: ReviewContext) -> Any:
    # ``!= ""`` rather than truthiness, matching ``_approved_chats_matches``' own read: a chat id is
    # stringified, and ``0`` is falsy but not absent.
    chat_id = ctx.args.get("chat_id", "")
    return [str(chat_id)] if chat_id != "" else NO_VALUE


def _telegram_result_chats(ctx: ReviewContext) -> Any:
    items = ctx.raw_data if isinstance(ctx.raw_data, list) else [ctx.raw_data]
    chat_ids = sorted({str(cid) for item in items if (cid := getattr(item, "chat_id", None)) is not None})
    return chat_ids or NO_VALUE


def _jira_project_keys(ctx: ReviewContext) -> Any:
    """``jira_create_issue`` carries ``project_key`` directly; every other Jira tool carries only
    ``issue_key``, whose ``PROJ-123`` prefix is the project -- the same two-step read
    ``_approved_project_keys_matches`` performs."""
    project_key = ctx.args.get("project_key", "") or ""
    if not project_key:
        issue_key = ctx.args.get("issue_key", "") or ""
        project_key = issue_key.split("-")[0] if "-" in issue_key else ""
    return [project_key] if project_key else NO_VALUE


def _jira_result_project_keys(ctx: ReviewContext) -> Any:
    """Every project present across a search's results -- ``approved_project_keys_all_results``'
    value. A JQL search has no single ``issue_key`` argument; each result's key prefix is its project."""
    items = ctx.raw_data if isinstance(ctx.raw_data, list) else [ctx.raw_data]
    keys = {k.rsplit("-", 1)[0] for item in items if "-" in (k := getattr(item, "key", "") or "")}
    return sorted(keys) or NO_VALUE


def _assets_schema_ids(ctx: ReviewContext) -> Any:
    """The schema id of the one object a read returns (the first, when ``raw_data`` is a list)."""
    items = ctx.raw_data if isinstance(ctx.raw_data, list) else [ctx.raw_data]
    schema_id = str(getattr(items[0], "schema_id", "") or "") if items else ""
    return [schema_id] if schema_id else NO_VALUE


def _assets_result_schema_ids(ctx: ReviewContext) -> Any:
    """Every schema present across a search's results -- ``approved_schema_ids_all_results``' value."""
    items = ctx.raw_data if isinstance(ctx.raw_data, list) else [ctx.raw_data]
    ids = {s for item in items if (s := str(getattr(item, "schema_id", "") or ""))}
    return sorted(ids) or NO_VALUE


def _confluence_space_keys(ctx: ReviewContext) -> Any:
    raw = ctx.raw_data
    space_key = ctx.args.get("space_key") or (raw.get("space_key") if isinstance(raw, dict) else "") or ""
    return [space_key] if space_key else NO_VALUE


def _salesforce_object_types(ctx: ReviewContext) -> Any:
    """``salesforce_search`` takes a comma-separated ``object_types``; ``salesforce_get_record`` a
    single ``object_type``. An unscoped search reaches Salesforce's whole globally-searchable set,
    which is too broad to derive a rule from -- no value, so nothing is proposed."""
    if "object_types" in ctx.args:
        requested = [t.strip() for t in (ctx.args.get("object_types") or "").split(",") if t.strip()]
        return requested or NO_VALUE
    object_type = ctx.args.get("object_type", "") or ""
    return [object_type] if object_type else NO_VALUE


def _task_list_ids(ctx: ReviewContext) -> Any:
    """``tasks_move_task`` carries a source and a destination list instead of one ``task_list_id``,
    and a rule for a move has to cover both ends -- one scoped to only one of them would let a task
    move into (or out of) a list the user never approved."""
    if "task_list_id" in ctx.args:
        task_list_id = ctx.args.get("task_list_id") or ""
        return [task_list_id] if task_list_id else NO_VALUE
    source = ctx.args.get("source_list_id", "") or ""
    destination = ctx.args.get("destination_list_id", "") or ""
    return sorted({source, destination}) if source and destination else NO_VALUE


# ── The scope catalogue ─────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ProposableScope:
    """One scope a surface may offer, and everything either surface needs to know about it.

    ``verbs`` is what makes a width explicit: a scope declares the verbs it can govern, and the
    operation keys follow from the tool registry (``operations_for``). ``excludes`` names the
    operation keys that derivation over-reaches -- an operation whose arguments cannot carry this
    scope's identity at all, so a rule naming it could never match and must be rejected at write
    time rather than silently stored.

    ``condition`` is set only for the two *condition* scopes the calendar read family offers as
    plain rules ("any event with no external attendees"). They have no resource identity to scope
    to, so their shape is the honestly-unconditional ``<connector>.anything`` scope carrying one
    ``when:``.
    """

    id: str
    predicate: str
    scope_type: str
    connector: str
    verbs: frozenset[Verb]
    value_of: Callable[[ReviewContext], Any]
    hint: str
    widening_group: str
    excludes: frozenset[str] = frozenset()
    condition: tuple[str, Any] | None = None
    widenable: bool = True
    fixed_value: Any = NO_VALUE


def _scope(
    predicate: str,
    scope_type: str,
    connector: str,
    verbs: Iterable[Verb],
    value_of: Callable[[ReviewContext], Any],
    hint: str,
    *,
    entry_id: str | None = None,
    group: str | None = None,
    excludes: Iterable[str] = (),
    condition: tuple[str, Any] | None = None,
    widenable: bool = True,
) -> ProposableScope:
    """``id`` and ``widening_group`` default to the two things that are almost always right: the
    predicate identifies the entry, and every entry of one scope type widens into the others of that
    type. Both are overridden where the predicate names force it -- see ``PROPOSABLE_SCOPES`` -- and a
    condition scope always gets its own id and group, since every one of them shares the predicate
    ``always_allow`` and differs only in the condition it carries."""
    resolved_id = entry_id or (predicate if condition is None else f"{scope_type}/{condition[0]}")
    return ProposableScope(
        id=resolved_id, predicate=predicate, scope_type=scope_type, connector=connector,
        verbs=frozenset(verbs), value_of=value_of, hint=hint,
        widening_group=group or (scope_type if condition is None else resolved_id),
        excludes=frozenset(excludes), condition=condition, widenable=widenable,
    )


# Declaration order is proposal order within a connector, and it is deliberately **identity scopes
# before attribute scopes before condition scopes** -- narrowest first, so the popup never offers
# "every file you own" ahead of "this one folder".
_STATIC_SCOPES: tuple[ProposableScope, ...] = (
    # ── Drive (with Sheets/Docs, which address a Drive file) ───────────────────────────────────
    #
    # One scope type, four predicate names, because the old rule model named the same folder check
    # once per verb that needed it. Reads and edits read the item's own parents; the upload reads the
    # destination out of args, since the file does not exist yet; the move needs both ends.
    _scope("approved_folder", "drive.folder", "drive", (Verb.READ, Verb.DOWNLOAD), _folder_ids, "this folder"),
    _scope(
        "approved_sandbox_folder", "drive.folder", "drive",
        (Verb.UPDATE, Verb.RESTRUCTURE, Verb.DELETE),
        _folder_ids, "this folder",
    ),
    _scope("parent_folder_allowlist", "drive.folder", "drive", (Verb.ADD,), _args_values("parent_folder_id"), "this folder"),
    _scope("move_within_approved_folders", "drive.folder", "drive", (Verb.MOVE,), _move_folder_ids, "these folders"),
    _scope("i_am_owner", "drive.owned_by_me", "drive", (Verb.READ, Verb.DOWNLOAD), _no_value_needed, "if I own it"),
    # ── Gmail ─────────────────────────────────────────────────────────────────────────────────
    _scope("i_am_sender", "gmail.sender", "gmail", (Verb.READ, Verb.DOWNLOAD, Verb.MOVE), _no_value_needed, "if I'm sender"),
    _scope(
        "trusted_sender_domain", "gmail.sender_domain", "gmail",
        (Verb.READ, Verb.DOWNLOAD, Verb.MOVE), _sender_domain, "this sender domain",
    ),
    _scope("label_name_allowlist", "gmail.label", "gmail", (Verb.UPDATE,), _args_values("label_name"), "this label"),
    # Archiving is allowed only when the message already carries the label, checked against its live labels.
    _scope("label_match", "gmail.label", "gmail", (Verb.MOVE,), _not_proposed, "this label"),
    # Gmail drafting is unconditional (``always_allow`` under ``gmail.create_draft``), and
    # modelling it as an explicit "anything in Gmail" scope is the point -- an unconditional grant
    # that reads as unconditional. It is never widenable: a scope with no resource identity must not
    # be offered a one-click width increase, and ``add`` is a write-family verb, and this scope
    # is still never widenable.
    _scope(
        "always_allow", "gmail.anything", "gmail", (Verb.ADD,), _no_value_needed, "",
        group="gmail.anything", widenable=False, excludes=("gmail.create_label",),
    ),
    # ── Calendar ──────────────────────────────────────────────────────────────────────────────
    #
    # ``calendar.out_of_office`` and ``calendar.working_location`` always act on your own primary
    # calendar and carry no ``calendar_id`` argument at all, so ``personal_calendar`` has nothing to
    # check for them -- derivation over their ``add``/``update`` verbs has to be told so.
    _scope(
        "personal_calendar", "calendar.calendar", "calendar",
        (Verb.READ, Verb.ADD, Verb.UPDATE, Verb.DELETE), _args_values("calendar_id"),
        "this calendar", excludes=("calendar.out_of_office", "calendar.working_location"),
    ),
    _scope("i_am_organizer", "calendar.organized_by_me", "calendar", (Verb.READ,), _no_value_needed, "if I organize it"),
    # ── Slack ─────────────────────────────────────────────────────────────────────────────────
    #
    # ``read`` and ``search`` are two verbs of one scope, not two allowlists: they share the
    # ``slack.read_messages`` operation key, and each carries the predicate whose value that verb
    # can actually be measured from -- args for a single channel, every result for a search.
    _scope("approved_channel", "slack.channel", "slack", (Verb.READ,), _slack_channel, "this channel"),
    _scope("approved_channel_all_results", "slack.channel", "slack", (Verb.SEARCH,), _slack_result_channels, "this channel"),
    _scope(
        "approved_recipient", "slack.channel", "slack", (Verb.SEND,), _slack_channel, "this channel",
        excludes=("slack.create_group_chat",),
    ),
    # The channel-kind attributes are mutually exclusive descriptions of one channel, not degrees of
    # the same scope, so each gets its own widening group: "my own DM" must never offer "…and every
    # group DM" as a widening of itself.
    _scope("dm_with_myself", "slack.channel_kind", "slack", (Verb.READ,), _no_value_needed, "my own DM", group="slack.channel_kind/self_dm"),
    _scope("group_dm", "slack.channel_kind", "slack", (Verb.READ,), _no_value_needed, "this group DM", group="slack.channel_kind/group_dm"),
    # ── Telegram ──────────────────────────────────────────────────────────────────────────────
    _scope("approved_chats", "telegram.chat", "telegram", (Verb.READ, Verb.SEND), _telegram_chat, "this chat"),
    _scope("approved_chats_all_results", "telegram.chat", "telegram", (Verb.SEARCH,), _telegram_result_chats, "this chat"),
    # ── Jira ──────────────────────────────────────────────────────────────────────────────────
    _scope(
        "approved_project_keys", "jira.project", "jira",
        (Verb.READ, Verb.DOWNLOAD, Verb.ADD, Verb.UPDATE), _jira_project_keys, "this project",
    ),
    _scope("approved_project_keys_all_results", "jira.project", "jira", (Verb.SEARCH,), _jira_result_project_keys, "this project"),
    _scope("i_am_reporter", "jira.my_issues", "jira", (Verb.READ,), _no_value_needed, "if I'm reporter", group="jira.my_issues/reporter"),
    _scope("i_am_assignee", "jira.my_issues", "jira", (Verb.READ,), _no_value_needed, "if I'm assignee", group="jira.my_issues/assignee"),
    # ── Assets ────────────────────────────────────────────────────────────────────────────────
    _scope("approved_schema_ids", "assets.schema", "assets", (Verb.READ,), _assets_schema_ids, "this schema", excludes=("assets.read_tickets",)),
    _scope("approved_schema_ids_all_results", "assets.schema", "assets", (Verb.SEARCH,), _assets_result_schema_ids, "this schema", excludes=("assets.read_tickets",)),
    # ── Confluence ────────────────────────────────────────────────────────────────────────────
    _scope(
        "approved_space_keys", "confluence.space", "confluence",
        (Verb.READ, Verb.DOWNLOAD, Verb.ADD, Verb.UPDATE), _confluence_space_keys, "this space",
    ),
    _scope(
        "i_am_author", "confluence.authored_by_me", "confluence",
        # ``download`` as well as ``read``: ``confluence_download_attachment`` fetches the page for
        # its own preview before gating and passes that same page as ``raw_data``, so authorship is
        # exactly as checkable there as on a page read.
        (Verb.READ, Verb.DOWNLOAD), _no_value_needed, "if I'm author",
    ),
    # ── Salesforce ────────────────────────────────────────────────────────────────────────────
    #
    # Both Salesforce read tools share the ``read`` verb, and each has its own scope: a record read
    # is scoped by object type, a report run by report id. Neither scope can measure the other's
    # operation key. The object-type scope also covers adding and updating records of that type,
    # including the batch tools.
    _scope(
        "approved_object_types", "salesforce.object_type", "salesforce",
        (Verb.READ, Verb.SEARCH, Verb.ADD, Verb.UPDATE), _salesforce_object_types, "this object type",
        excludes=("salesforce.run_report",),
    ),
    _scope(
        "approved_report_ids", "salesforce.report", "salesforce", (Verb.READ,), _args_values("report_id"),
        "this report", excludes=("salesforce.read_record",),
    ),
    # ── Tasks ─────────────────────────────────────────────────────────────────────────────────
    _scope(
        "approved_task_list", "tasks.list", "tasks",
        (Verb.ADD, Verb.UPDATE, Verb.MOVE), _task_list_ids, "this list",
    ),
    # ── Contacts ──────────────────────────────────────────────────────────────────────────────
    # ``label_name_allowlist`` is the one predicate that genuinely serves two scope types (see
    # ``scopes.SCOPE_SELECTORS``' own tuple for it), so this entry cannot be identified by its
    # predicate alone the way every other one is.
    _scope(
        "label_name_allowlist", "contacts.label", "contacts", (Verb.UPDATE,), _args_values("label_name"),
        "this label", entry_id="contacts.label", excludes=("contacts.edit",),
    ),
    # ── Condition scopes (no resource identity -- see ProposableScope.condition) ───────────────
    _scope(
        "always_allow", "calendar.anything", "calendar", (Verb.READ,), _no_value_needed,
        "no external attendees", condition=("no_external_attendees", None), widenable=False,
    ),
    _scope(
        "always_allow", "calendar.anything", "calendar", (Verb.READ,), _no_value_needed,
        "non-private events", condition=("not_private", None), widenable=False,
    ),
)


# The static scopes plus one per-tool Always allow scope for every upstream tool at the `auto` ceiling
# (``set_upstream_scopes``). Readers must go through the module attribute: it is rebound.
PROPOSABLE_SCOPES: tuple[ProposableScope, ...] = _STATIC_SCOPES


def _by_group(entries: tuple[ProposableScope, ...]) -> dict[str, tuple[ProposableScope, ...]]:
    grouped: dict[str, list[ProposableScope]] = {}
    for entry in entries:
        grouped.setdefault(entry.widening_group, []).append(entry)
    return {group: tuple(members) for group, members in grouped.items()}


_SCOPES_BY_GROUP: dict[str, tuple[ProposableScope, ...]] = _by_group(PROPOSABLE_SCOPES)

# Public alias -- the Settings page builds its "add a rule" scope picker directly off this (one
# entry per widening group, the same grouping `rules_for_scope_group` itself keys on), rather than
# re-deriving the grouping from `PROPOSABLE_SCOPES` a second time.
SCOPES_BY_GROUP: dict[str, tuple[ProposableScope, ...]] = _SCOPES_BY_GROUP


def set_upstream_scopes(scopes_: Iterable[ProposableScope]) -> None:
    """Replace the upstream part of ``PROPOSABLE_SCOPES``: the static scopes plus ``scopes_``.
    ``_SCOPES_BY_GROUP`` (the object ``SCOPES_BY_GROUP`` aliases) is updated in place, new keys first
    and stale keys deleted after, so a concurrent reader never sees it empty."""
    global PROPOSABLE_SCOPES
    PROPOSABLE_SCOPES = (*_STATIC_SCOPES, *scopes_)
    new = _by_group(PROPOSABLE_SCOPES)
    _SCOPES_BY_GROUP.update(new)
    for stale in [group for group in _SCOPES_BY_GROUP if group not in new]:
        _SCOPES_BY_GROUP.pop(stale, None)

# Risk order, so a widening list reads narrowest-first and a destructive or send widening is never
# the one a hurried click lands on.
_FAMILY_ORDER: tuple[VerbFamily, ...] = (
    VerbFamily.READ, VerbFamily.WRITE, VerbFamily.SEND, VerbFamily.DESTRUCTIVE,
)
_VERB_ORDER: tuple[Verb, ...] = tuple(Verb)


def verb_sort_key(verb: Verb) -> tuple[int, int]:
    """Risk order for a verb: read family first, destructive last, stable within a family."""
    return _FAMILY_ORDER.index(VERB_FAMILY[verb]), _VERB_ORDER.index(verb)


def scope_needs_value(scope: ProposableScope) -> bool:
    """Whether ``scope`` has a resource identity to type in, or is a value-less attribute/condition
    scope ("if I own it", "no external attendees") that only ever needs a verb selection. The
    Settings page uses this to decide whether its "add a rule" form shows a value field for a given
    scope group -- a group is homogeneous on this (every member of one widening group shares a
    value shape), so checking the group's first entry is enough."""
    return scope.fixed_value is NO_VALUE and scope.value_of is not _no_value_needed


def operations_for(scope: ProposableScope, verb: Verb) -> frozenset[str]:
    """Every operation key ``scope`` can govern for ``verb`` -- derived from the tool registry, not
    declared. ``registry.operation_verbs`` is what makes the three double-verb keys
    (``slack.read_messages``, ``telegram.read_chat_messages``, ``calendar.create_modify_event``)
    resolve correctly: each appears under both of its verbs, so a rule for one verb of such a key
    never silently claims the other."""
    if verb not in scope.verbs:
        return frozenset()
    return frozenset(
        operation
        for operation in ALL_OPERATIONS
        if connector_of_operation(operation) == scope.connector
        and verb in registry.operation_verbs(operation)
        and operation not in scope.excludes
        and operation not in registry.RULE_EXEMPT_OPERATIONS
    )


# ── Proposals ───────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Widening:
    """One named, opt-in step beyond a proposal's own single operation key: "also allow format".

    ``pairs`` is the exact set of ``(predicate, operation_key)`` this widening adds and nothing
    more, so a rule set is a plain union of the narrow proposal's pair and whichever widenings the
    user took -- there is no expansion step that could round up to a verb family. A widening can add
    a *predicate* for an operation key the proposal already covers (a Slack read widened to search
    is the same key under its all-results predicate), which is why the unit here is a pair rather
    than an operation key.
    """

    verb: Verb
    pairs: frozenset[tuple[str, str]]

    @property
    def operations(self) -> frozenset[str]:
        return frozenset(operation for _predicate, operation in self.pairs)


@dataclass(frozen=True)
class RuleProposal:
    """One rule a surface may offer for the call under review, at its narrowest.

    ``operations`` is always exactly the one operation key that was gated, so accepting a proposal
    as-is never allows more than the call it came from. ``widenings`` is everything beyond that,
    each named and chosen separately.
    """

    scope: ProposableScope
    value: Any
    verb: Verb
    operation: str
    widenings: tuple[Widening, ...] = ()

    @property
    def pairs(self) -> frozenset[tuple[str, str]]:
        return frozenset({(self.scope.predicate, self.operation)})

    @property
    def operations(self) -> frozenset[str]:
        return frozenset({self.operation})


def _candidate_value(scope: ProposableScope, ctx: ReviewContext) -> Any:
    """``scope``'s value for this call, or ``NO_VALUE`` if it is not a candidate.

    The value builder only finds the field; whether the scope actually contains this item is the
    **selector's** own answer (``scopes.SCOPE_SELECTORS``, or ``conditions.CONDITION_SELECTORS`` for
    a condition scope). That is what lets one registry replace separate suggestion tables: a
    value-less attribute scope has nothing to derive and is decided entirely by its selector, and
    a valued scope is only proposed when the value derived from the item would have accepted that
    same item. A selector that raises is a non-match, never a crash in a popup -- the same
    fail-closed posture ``policy.engine.evaluate`` takes.
    """
    value = scope.value_of(ctx)
    if value is NO_VALUE:
        return NO_VALUE
    try:
        if scope.condition is not None:
            selector = conditions.CONDITION_SELECTORS.get(scope.condition[0])
            if selector is None or not selector.holds(scope.condition[1], ctx):
                return NO_VALUE
            return value
        scope_selector = (
            scopes.SCOPE_SELECTORS.get(scope.predicate) or scopes.NEW_SCOPE_SELECTORS.get(scope.predicate)
        )
        if scope_selector is None or not scope_selector.matches(value, ctx):
            return NO_VALUE
    except Exception:
        return NO_VALUE
    return value


def _widenings_for(scope: ProposableScope, verb: Verb, operation: str) -> tuple[Widening, ...]:
    """Every verb the proposal's scope group can govern beyond what the proposal itself covers, as
    one ``Widening`` each. An unwidenable scope (``<connector>.anything``) gets none."""
    if not scope.widenable:
        return ()
    narrow = frozenset({(scope.predicate, operation)})
    group = _SCOPES_BY_GROUP[scope.widening_group]
    widenings: list[Widening] = []
    for candidate_verb in sorted({v for entry in group for v in entry.verbs}, key=verb_sort_key):
        pairs = frozenset(
            (entry.predicate, op)
            for entry in group
            for op in operations_for(entry, candidate_verb)
        ) - narrow
        if pairs:
            widenings.append(Widening(verb=candidate_verb, pairs=pairs))
    return tuple(widenings)


def proposals_for(tool: str, ctx: ReviewContext) -> list[RuleProposal]:
    """Every rule a surface may offer for a gated call on ``tool``, narrowest scope first.

    One pass over ``PROPOSABLE_SCOPES``: the candidates are the scopes of this tool's own connector
    that can govern the verb this tool performs, and the survivors are the ones whose selector
    confirms the item. An ungoverned tool (no operation key), an unknown tool, or one whose verb no
    scope of its connector governs yields nothing -- the popup's "Always allow" button then simply
    doesn't render.
    """
    entry = TOOL_REGISTRY.get(tool)
    if entry is None or entry.operation is None or entry.verb is None:
        return []
    if entry.operation in registry.RULE_EXEMPT_OPERATIONS:
        return []  # no rule can cover it (ADR 0322): offering "Always allow" would write a dead rule
    connector = connector_of_operation(entry.operation)
    proposals: list[RuleProposal] = []
    for scope in PROPOSABLE_SCOPES:  # the module attribute: set_upstream_scopes rebinds it
        if scope.connector != connector or entry.verb not in scope.verbs:
            continue
        if entry.operation in scope.excludes:
            continue
        value = _candidate_value(scope, ctx)
        if value is NO_VALUE:
            continue
        proposals.append(
            RuleProposal(
                scope=scope, value=value, verb=entry.verb, operation=entry.operation,
                widenings=_widenings_for(scope, entry.verb, entry.operation),
            )
        )
    return proposals


# ── The one writer ──────────────────────────────────────────────────────────────────────────────


def _rules_from_pairs(
    pairs: Iterable[tuple[str, str]], value: Any, conditions_of: Mapping[str, tuple[tuple[str, Any], ...]],
) -> list[PolicyRule]:
    """Turn ``(predicate, operation_key)`` pairs into merged ``PolicyRule``s with stable ids.

    The single point every surface's write goes through. ``store.merge_rules`` does the rest: rules
    that agree on ``(predicate, value, conditions)`` become one row spanning every operation key
    they covered, under the content-derived id that row will always have. Iteration is sorted, so
    the same intent produces the same rule list -- and therefore the same YAML -- regardless of the
    order a caller happened to discover its pairs in.
    """
    by_predicate: dict[str, set[str]] = {}
    for predicate, operation in sorted(pairs):
        by_predicate.setdefault(predicate, set()).add(operation)
    return store.merge_rules([
        PolicyRule(
            id=predicate, predicate=predicate, value=value,
            operations=frozenset(operations), conditions=conditions_of.get(predicate, ()),
        )
        for predicate, operations in sorted(by_predicate.items())
    ])


def rules_for_proposal(proposal: RuleProposal, widenings: Iterable[Widening] = ()) -> list[PolicyRule]:
    """The popup's intent: this proposal, plus whichever widenings the user explicitly took.

    With no widenings the result is one rule covering one operation key. ``widenings`` need not come
    from this proposal's own list -- a caller passing an unrelated one gets exactly the pairs it
    names, since nothing here expands beyond a pair.
    """
    pairs = set(proposal.pairs)
    for widening in widenings:
        pairs |= widening.pairs
    conditions_of = {
        entry.predicate: (entry.condition,)
        for entry in _SCOPES_BY_GROUP[proposal.scope.widening_group]
        if entry.condition is not None
    }
    return _rules_from_pairs(pairs, proposal.value, conditions_of)


def rules_for_scope_group(group: str, value: Any, verbs: Iterable[Verb]) -> list[PolicyRule]:
    """Settings' intent: one scope, one value, a set of verbs -- the shape a
    ``resource_grants.GrantCapability`` toggle has always had, now expressed in the same vocabulary
    the popup uses.

    ``group`` is a widening group, which is a scope type except where value-less attribute
    predicates are mutually exclusive variants of one type (``slack.channel_kind``, ``jira.
    my_issues``) -- see ``ProposableScope.widening_group``. An unknown group yields no rules rather
    than raising: fail closed, the same way an unrecognised predicate does everywhere else here.
    """
    entries = _SCOPES_BY_GROUP.get(group, ())
    wanted = frozenset(verbs)
    pairs = {
        (entry.predicate, operation)
        for entry in entries
        for verb in wanted
        for operation in operations_for(entry, verb)
    }
    conditions_of = {entry.predicate: (entry.condition,) for entry in entries if entry.condition is not None}
    fixed = next((entry.fixed_value for entry in entries if entry.fixed_value is not NO_VALUE), NO_VALUE)
    return _rules_from_pairs(pairs, value if fixed is NO_VALUE else fixed, conditions_of)


__all__ = [
    "ALL_OPERATIONS",
    "NO_VALUE",
    "PROPOSABLE_SCOPES",
    "SCOPES_BY_GROUP",
    "set_upstream_scopes",
    "ProposableScope",
    "RuleProposal",
    "Widening",
    "connector_of_operation",
    "verb_sort_key",
    "operations_for",
    "proposals_for",
    "rules_for_proposal",
    "rules_for_scope_group",
    "scope_needs_value",
]
