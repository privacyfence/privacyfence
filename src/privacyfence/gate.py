"""Shared gating helper: auto-accept check -> popup -> audit log.

Every gated call resolves inside gated_call(): the data is fetched, an
auto-accept rule may skip the popup entirely, otherwise a popup shown
through the pluggable ApprovalUI seam (approval_ui.py) asks a human. Two
postures, chosen per call by whether the active ApprovalUI exposes a
``deferred_registry`` (approval_ui.py's own docstring):

- **No registry** (any ApprovalUI that has nowhere to send a human a
  reviewable link -- WebApprovalUI, the only implementation, always has
  one, so this path is dormant today but the seam still generalizes to
  it -- see approval_ui.py's own docstring). gated_call()
  blocks until the popup returns; there is no pending-approval handshake,
  so Claude never holds a tool that can release gated data on its own.
- **A registry** (WebApprovalUI): gated_call() still resolves inline,
  identically, *if a human decides within ``registry.hold_window`` seconds*
  (default 30s). If not, it returns a structured
  ``{"status": "approval_pending", "approval_id", "url", ...}`` result
  instead of continuing to block. The human interaction keeps
  running in the background; when it concludes, the outcome lands in
  approvals.py's decision ledger, keyed by the whole request and what its
  card showed (approvals.binding_key, ADR 0175). Claude re-issuing the identical tool call finds
  that ledger entry (``_resolve_decision``'s consume_ledger() check, below,
  which every call -- deferred or not -- makes first) and releases the data
  without a second prompt. There is still no tool that takes an
  ``approval_id`` and returns content: the only path to data is the
  original gated call, replayed with identical arguments, exactly as before
  -- see approvals.py's own module docstring for the full protocol and why
  the security invariant survives it unchanged.

Approvals are not serialized: the web surface's whole point is several
approvals pending at once, so there is no one-dialog-at-a-time lock. What
such a lock would also have bought -- "was this already covered by a rule
created while it was queued?" -- is an explicit re-check at the top of each
gate's interaction (see each branch's own ``_interact`` closure), for
whichever request happens to still be mid-interaction when a rule changes,
plus the rules-changed re-evaluation broadcast
(approvals.PendingApprovalRegistry.reevaluate_all(), subscribed below) for
anything that's already moved into the pending/registry state.

  gate="review"  (read tools)
    Popup offers Deny / Allow once / and — for every v2 scope that plausibly contains the item
    under review — an Always allow button, one per candidate (policy.propose.proposals_for()).
    Most operations only ever have one candidate, so this is a single button; a handful of
    connectors (Drive, Calendar, Jira, Confluence) can have 2+ scopes match the same item at once
    (a file you own that's also in an approved folder, say) and render one button each. Clicking
    any of them proposes (with a second confirmation dialog, policy.describe.confirmation_text())
    a standing rule for similar future reads, written straight to the v2 auto_accept: section
    (auto_accept.add_policy_v2_rules) -- the same one writer Settings and the MCP bridge use.

  gate="popup"   (write tools)
    Popup offers Deny / Allow once by default. Auto-accepting writes
    silently is a materially bigger blast radius than auto-accepting reads,
    so Always allow is not offered on most write popups. Two narrow, opt-in
    exceptions to that rule, each scoped to avoid reopening it wholesale:

    - A small set of operations expected to be called repeatedly against
      the same file in quick succession (see
      auto_accept.TEMP_ACCEPT_ELIGIBLE_OPERATIONS) get a lighter-weight
      concession instead of a standing Always allow rule: clicking Allow
      once on one of these also auto-accepts further calls of the same
      operation against that same file for 5 minutes, in memory only
      (never written to settings.yaml, gone on daemon restart). Clicking
      Allow once on one of these operations arms this grace window
      automatically -- the popup discloses it with a plain caption
      (approval_window_html.py's temp_accept_eligible), not a separate control.
    - A separate, small set of operations with a resource-identity-scoped v2 proposal of their own
      (policy.propose.proposals_for() again -- one Gmail label, one calendar, one Jira project, one
      Confluence space, one Tasks list; never a bare "accept every future write of this type"
      toggle) get an actual Always allow button, proposing that rule scoped to the item just acted
      on -- the same second-confirmation-dialog flow the review branch already uses, reused here
      rather than reinvented.

    See the popup-gate branch below for where both actually get armed.

PII gate: read tools only (``gate="review"``). Before any auto-accept check,
the scan text (``pii_scan_text`` if the caller provided one, otherwise the
same ``details`` shown in the popup) is scanned by pii_detector.py for
likely Hungarian/English/German personal data. A match overrides a matching
auto-accept rule — the call is routed to the normal interactive popup
regardless — which is then tinted, and after the user clicks Allow once (or
Always allow), one more explicit "Are you sure?" dialog is required before the
decision is finalized. Declining it is treated the same as denying the
original request. Auto-accept rules are typically scoped to metadata (sender
domain, folder, "I am the organizer") rather than content, so a rule that
would silently pass through PII-bearing content still gets a human in the
loop for that specific item.

Write tools (``gate="popup"``) never run this real scan: the gate exists to
catch personal data flowing from an external source into Claude's context,
and a write is normally content Claude itself already generated going the
other way, to a tool Claude already described in chat -- there's no external
PII to intercept on that side. ``write_content_flags`` (below) is a
deliberately weaker, informational-only signal for the general write case.

PII-refinement trial capture, opt-in and off by default (pii_detection.
audit_match_details in settings.yaml -- see pii_detector.
is_pii_audit_match_details_enabled()): every audit entry always records
*which* category(ies) pii_detector.py flagged (``pii_categories`` --
category labels only, same thing the popup banner already shows, so this
part is always on). When the trial setting is also on, the entry's
``pii_match_details`` additionally carries the literal matched text (or a
redacted form for a value-bearing category -- see pii_detector.
describe_match_for_audit()) for a request that was actually approved, or a
fixed "details hidden" placeholder -- never the matched text -- for one
that wasn't. See _pii_match_details_for_audit() and AuditEntry's own
docstring in audit_log.py for the full contract.

One narrow, deliberate exception: ``upload_pii_scan_text``, only ever set by
drive_upload_file. Its payload (an arbitrary local file via ``local_path``,
or inline bytes via ``content_base64``) breaks the "Claude already generated
this" premise above -- it can be content Claude never read at all. When set,
this runs the same real scan (``upload_pii_categories``) and the same forced
second confirmation (``_confirm_pii_or_deny``) the read side gets, gated
strictly to this one operation rather than reopening "writes get the PII
gate" as a general rule.

A second, narrower exception on the *read* side: ``pii_already_reviewed``, set
by a caller that can prove the exact content behind this read is content
PrivacyFence itself wrote to this same file, still completely unchanged
since -- e.g. drive_get_file_content reading back a Google Doc whose Drive
``modifiedTime`` still matches the value recorded right after PrivacyFence's
own last write to it (see connectors/drive.py's ``own_write_revisions``).
``pii_categories`` still feeds the audit log's ``pii_detected`` field
faithfully either way; this only suppresses the forced second confirmation,
on the theory that a human already saw this exact content in the write's own
approval popup and re-confirming it on every subsequent re-read is pure
friction, not an extra safety check. The instant anything else modifies the
file -- a human collaborator, another app, a different Claude session --
``modifiedTime`` no longer matches and the very next read goes through the
ordinary PII gate again, no manual revocation needed.

Callers should pass ``pii_scan_text`` whenever a review-gate ``details_text``
mixes structural envelope metadata (an email's From/To headers, a chat
message's channel/sender, a page's author) with the actual content (body,
message text, description) -- that metadata is present on every item
regardless of what it says and will otherwise make the PII gate fire on
essentially every read. ``pii_scan_text`` should carry only the actual
content being read. Same reasoning applies to ``upload_pii_scan_text``.
"""
from __future__ import annotations

import asyncio
import contextvars
import functools
import hashlib
import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, cast

from .agent_identity import agent_scope
from .approval_ui import get_approval_ui
from .approval_window_html import NARROW, WIDE
from .approvals import DEFAULT_MAX_PENDING, ApprovalPending, PendingApproval, PendingApprovalRegistry, binding_key, card_digest
from .audit_log import APPROVED_LIKE_DECISIONS, AuditEntry, allowed_by_for, current_week, get_audit_logger, set_released_request_id
from .auto_accept import (
    PERSONAL_DATA_INLINE_READ_TOOLS,
    PERSONAL_DATA_READ_TOOLS,
    PERSONAL_DATA_RULE_TOOLS,
    TOOL_TO_GATE,
    TOOL_TO_OPERATION,
    ReviewContext,
    add_policy_v2_rules,
    add_rules_changed_listener,
    get_policy_rows,
    get_policy_v2_store_rules,
    is_temp_accepted,
    policy_row_ids_for,
    register_temp_accept,
    remove_policy_v2_rule,
    temp_accept_key,
)
from . import latency, org_rules
from .deny_feedback import DenialFeedback, EarlierDecision, denial_message
from .policy import catalogue as policy_catalogue
from .policy import describe as policy_describe
from .policy import engine as policy_engine
from .policy import propose as policy_propose
from .policy import scope_rows as policy_scope_rows
from .policy import scopes as policy_scopes
from .principal import current_principal
from .scoped_tokens import REVOKED_SCOPE, ScopedToken, current_store, current_token_scope
from .pii_detector import (
    PIIAuditMatch,
    describe_match_for_audit,
    detect_pii_categories,
    is_pii_audit_match_details_enabled,
    scan_pii_for_audit,
)

logger = logging.getLogger(__name__)


class GateDeniedError(RuntimeError):
    """Raised by ``gated_call()``/``propose_policy_change()``/
    ``_deny_unattended()`` for a call denied by policy or by the user's own
    decision -- "denied", never "failed". Composed only of static text (see
    each raise site below), with one exception: ``by_user()``, the human
    denial, may carry the deciding human's own deny note -- sanitized,
    capped and JSON-quoted behind a static label by
    deny_feedback.denial_message (ADR 0083). That text is the user's own
    words to their own agent, never connector or request data. Unlike the
    bare ``RuntimeError(str(exc))`` every
    connector's own ``_fetch``-style helper raises to wrap a ``*ClientError``
    (gmail_client.py and friends -- see that pattern in connectors/*.py),
    this type never carries a third party's own exception text.
    safe_errors.py's public_message() relies on exactly this distinction -- a bare
    ``RuntimeError`` is *not* trusted to reach an MCP client verbatim, but a
    named subclass (this one, plus approvals.TooManyPendingApprovalsError,
    approvals.IdenticalWriteAwaitingApprovalError and
    connector_registry.TooManyPrincipalsError, all reviewed the same way)
    is. Don't raise plain ``RuntimeError(...)`` in this module for that
    reason -- use this instead so a future call site here gets the same
    trust by construction rather than by accident.
    """

    @classmethod
    def by_user(cls, feedback: DenialFeedback, earlier: EarlierDecision | None = None) -> GateDeniedError:
        """A human's Deny, with whatever feedback they gave (ADR 0083), and
        -- when the call collected it from the decision ledger -- a static
        sentence saying it is that earlier decision reused (ADR 0090). The
        message always starts "Request denied by user." -- see
        deny_feedback.denial_message. The only constructor that may carry
        user text; unattended and policy denials keep their static text."""
        return cls(denial_message(feedback, earlier))


# Thin delegations to the pluggable ApprovalUI seam (approval_ui.py), kept as
# plain module-level functions -- rather than called as get_approval_ui().
# show_read_popup(...) inline at each call site below -- so this module
# still calls a bare name for each dialog.
# That's what lets every gate.py test
# monkeypatch e.g. gate.show_read_popup directly without knowing anything
# about ApprovalUI. get_approval_ui() is re-resolved on every call rather
# than bound once at import time, so a later init_approval_ui() swap (a
# different ApprovalUI implementation, e.g. one that sends the decision to
# a phone -- ADR 0005) takes effect immediately, not just for gate.py calls that happen
# after this module was first imported.


def show_popup(*args, **kwargs):
    return get_approval_ui().show_popup(*args, **kwargs)


def show_read_popup(*args, **kwargs):
    return get_approval_ui().show_read_popup(*args, **kwargs)


def show_pii_confirmation_popup(*args, **kwargs):
    return get_approval_ui().show_pii_confirmation_popup(*args, **kwargs)


def show_rule_confirmation_popup(*args, **kwargs):
    return get_approval_ui().show_rule_confirmation_popup(*args, **kwargs)


# Per-tool NARROW/WIDE card-stack shape. A handful of tools render WIDE
# despite otherwise looking like a NARROW case (e.g. slack_send_message/
# telegram_send_message/jira_add_comment), since NARROW has no mechanism at
# all to show a real message/comment body.
_TOOL_LAYOUT: dict[str, str] = {
    "gmail_get_message": WIDE, "gmail_get_thread": WIDE,
    "gmail_download_attachment": WIDE, "drive_download_file": WIDE,
    "confluence_download_attachment": WIDE,
    "salesforce_get_record": WIDE, "salesforce_search": WIDE, "salesforce_run_report": WIDE,
    "salesforce_export_report": WIDE,
    "salesforce_create_record": WIDE, "salesforce_update_record": WIDE,
    "salesforce_create_records": WIDE, "salesforce_update_records": WIDE,
    "grist_get_records": WIDE, "grist_export_records": WIDE, "grist_export_sql": WIDE, "grist_add_records": WIDE, "grist_update_records": WIDE,
    "grist_import_csv": WIDE, "grist_update_csv": WIDE,
    "assets_get_object": WIDE, "assets_search_objects": WIDE,
    "assets_get_related_objects": WIDE, "assets_get_connected_tickets": WIDE,
    "assets_export_objects": WIDE,
    "jira_get_issue": WIDE, "jira_search_issues_with_fields": WIDE, "jira_export_issues": WIDE, "jira_download_attachment": WIDE, "confluence_get_page": WIDE, "confluence_get_page_by_title": WIDE,
    "telegram_get_messages": WIDE, "telegram_search_messages": WIDE,
    "peek_get_comments": WIDE, "peek_get_stats": WIDE, "peek_get_page_html": WIDE, "peek_upload_page": WIDE,
    "peek_add_comment": WIDE, "peek_list_grants": WIDE,
    "miro_list_items": WIDE, "miro_get_items": WIDE, "miro_list_connectors": WIDE,
    "miro_create_items": WIDE, "miro_create_connectors": WIDE,
    "miro_update_items": WIDE,
    "drive_sheets_get_values": WIDE, "slack_get_channel_history": WIDE,
    "slack_get_thread_replies": WIDE, "slack_search_messages": WIDE,
    "drive_get_file_content": WIDE,
    "drive_get_revision_content": WIDE,
    "gmail_create_draft": WIDE, "gmail_reply_draft": WIDE,
    "drive_sheets_write_range": WIDE, "drive_upload_file": WIDE,
    "jira_create_issue": WIDE, "confluence_create_page": WIDE,
    "calendar_get_event_details": NARROW, "calendar_create_event": NARROW,
    "slack_send_message": WIDE, "telegram_send_message": WIDE, "jira_add_comment": WIDE,
    "slack_create_group_chat": NARROW,
    "gmail_reply_all_draft": WIDE,
    # Parallel to gmail_create_draft/gmail_reply_draft/gmail_reply_all_draft above --
    # same WIDE right-pane body-text preview, just with an extra Attachments row in the "Action to perform" card.
    "gmail_create_draft_with_attachments": WIDE, "gmail_reply_draft_with_attachments": WIDE,
    "gmail_reply_all_draft_with_attachments": WIDE,
    "gmail_add_label": NARROW, "gmail_remove_label": NARROW, "gmail_archive_message": NARROW,
    "gmail_create_filter": NARROW, "gmail_update_filter": NARROW, "gmail_create_label": NARROW,
    "drive_write_doc_content": WIDE, "drive_write_file_content": WIDE,
    "drive_docs_edit_content": WIDE,
    "drive_move_file": NARROW, "drive_copy_file": NARROW, "drive_set_file_tags": NARROW, "drive_tag_folder_tree": NARROW, "drive_sheets_add_sheet": NARROW,
    "drive_sheets_rename_sheet": NARROW, "drive_sheets_delete_dimensions": NARROW,
    "drive_sheets_format_range": NARROW, "drive_sheets_insert_dimensions": NARROW,
    "drive_add_comment": WIDE,
    "tasks_create_task": WIDE, "tasks_update_task": WIDE,
    "drive_docs_format_content": NARROW,
    "calendar_update_event": NARROW, "calendar_create_out_of_office": NARROW,
    "calendar_set_working_location": NARROW, "calendar_set_event_visibility": NARROW,
    "calendar_set_event_color": NARROW,
    "contacts_update": NARROW, "contacts_create": NARROW,
    "contacts_add_label": NARROW, "contacts_remove_label": NARROW,
    "jira_update_issue": NARROW, "jira_transition_issue": NARROW,
    "confluence_update_page": WIDE,
    "tasks_complete_task": NARROW,
    "tasks_uncomplete_task": NARROW, "tasks_move_task": NARROW,
    "apps_script_get_content": WIDE, "apps_script_write_content": WIDE,
    "apps_script_get_execution_log": WIDE,
}

# Every dialog this module shows (the approval popup itself, the PII
# confirmation, the "Always allow" rule confirmation) runs on this dedicated
# executor rather than asyncio.to_thread's default pool. That default pool
# (min(32, cpu_count + 4) workers) is shared with every connector's own
# blocking I/O (asyncio.to_thread wraps every *_client.py call the same way
# -- see connectors/slack.py's _fetch for one example). A handful of slow
# calls -- Slack's rate-limit retry sleeping out a Retry-After window is the
# one this was written for -- can occupy every worker in that shared pool,
# so giving popups their own dedicated lane connector I/O can never fill
# still matters regardless of worker count.
#
# Several workers, not one: approvals are not serialized (see module
# docstring), and several approvals showing at once is the web surface's
# whole point.
#
# Sized against approvals.DEFAULT_MAX_PENDING, not a literal worker count:
# every approval the registry considers "live" needs a worker parked on it
# for the whole time it's undecided (a worker blocks on an Event, not a
# compute budget -- cheap to over-provision), and a card past whatever this
# pool's size is renders as web/routes_approvals.py's "Preparing this
# request" placeholder until one frees up, forever, if the registry can
# hold more approvals live than this pool has workers for. Tying the two
# together here means a future change to one default can't silently
# reintroduce that stall in the other. daemon_main.py calls
# configure_popup_executor() right after constructing the real registry, to
# match settings.yaml's own web.approvals.max_pending override when one is
# given.
_popup_executor_max_workers = DEFAULT_MAX_PENDING
_popup_executor = ThreadPoolExecutor(
    max_workers=_popup_executor_max_workers, thread_name_prefix="pf-popup",
)


def configure_popup_executor(max_workers: int) -> None:
    """Resize ``_popup_executor`` to ``max_workers`` -- called once by
    daemon_main.py (both the local- and org-mode setup paths) right after
    it constructs the real ``PendingApprovalRegistry``, passing that
    registry's own ``max_pending`` so the two stay tied together even when
    settings.yaml's ``web.approvals.max_pending`` overrides the default this
    module was imported with (see ``_popup_executor``'s own comment).

    ``ThreadPoolExecutor`` has no public API to change its worker count in
    place, so this swaps in a fresh one; safe because daemon_main.py calls
    this during startup, before the web server accepts its first request --
    nothing has been submitted to the old executor yet. A no-op when the
    size already matches, so re-calling it (e.g. from a test) is harmless.
    """
    global _popup_executor, _popup_executor_max_workers
    if max_workers == _popup_executor_max_workers:
        return
    old = _popup_executor
    _popup_executor_max_workers = max_workers
    _popup_executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="pf-popup")
    old.shutdown(wait=False)


async def _run_in_popup_executor(func, *args, **kwargs) -> Any:
    """``await`` counterpart to ``asyncio.to_thread`` that runs on
    ``_popup_executor`` instead of the default pool -- see that executor's
    comment for why. ``asyncio.to_thread`` itself has no way to choose a
    different executor, hence this thin wrapper around
    ``loop.run_in_executor`` (which only accepts positional args, so a
    keyword-argument call is bound via ``functools.partial`` first).

    Copies the calling coroutine's ``contextvars.Context`` (via ``ctx.run``,
    the same mechanism ``asyncio.to_thread`` itself uses internally) rather
    than letting ``loop.run_in_executor`` submit ``func`` to the thread pool
    directly -- unlike ``loop.call_soon``, ``run_in_executor`` does *not*
    copy context on its own, so a bare submit would run ``func`` in that
    worker thread's own (empty) context instead of this call's. That
    silently resolved ``current_principal()`` back to the default
    principal for every popup this function drives that registers its own
    ``PendingApproval`` with no pre-registered one handed in --
    ``show_rule_confirmation_popup`` (propose_policy_change's confirmation,
    and the "Always allow" rule-creation sub-flow above) and
    ``show_pii_confirmation_popup`` chief among them (gated_call's own main
    review/popup path is unaffected: ``_resolve_decision`` already registers
    the approval before this function is ever called, in this coroutine's
    own correct context, and hands it in rather than letting one of these
    register a fresh one). A misattributed approval like that isn't just
    wrong bookkeeping: registry.list_pending(principal_id) is what org
    mode's ``/approvals`` filters on, so the human it was actually meant for
    would never see it -- and since nothing else in this build can decide
    on another principal's behalf, the call blocks on it forever.
    """
    loop = asyncio.get_running_loop()
    call = functools.partial(
        latency.timed_call(func, time.monotonic(), getattr(func, "__name__", "dialog")), *args, **kwargs,
    )
    ctx = contextvars.copy_context()
    return await loop.run_in_executor(_popup_executor, ctx.run, call)


def _deferred_registry() -> PendingApprovalRegistry | None:
    """The active ApprovalUI's deferred registry, if it has one -- see
    approval_ui.py's ``deferred_registry`` docstring and this module's own.
    Re-resolved on every call, same reasoning as show_read_popup/show_popup
    above: a later init_approval_ui() swap takes effect immediately.

    Also (re-)registers _on_rules_changed (below) with auto_accept.py on
    every call, rather than once at import time: add_rules_changed_listener
    is idempotent (a no-op if already registered), and tests/conftest.py's
    per-test reset clears auto_accept._rules_changed_listeners between
    tests -- a one-time import-time registration would silently stop firing
    after the first test that resets it. Cheap enough (a membership check
    against a short list) to just always do.
    """
    add_rules_changed_listener(_on_rules_changed)
    org_rules.add_changed_listener(_on_org_rules_changed)
    return get_approval_ui().deferred_registry


# Sentinel returned by _resolve_decision() when a call couldn't be decided
# within the registry's hold window -- distinguishes "genuinely still
# pending" from every real decision string ("accept"/"deny"/"accept_all"/
# "auto_accepted"), none of which this object could ever equal.
_PENDING = object()

# approvals.PendingApproval.final_decision -> the audit decision a call
# collecting it would have recorded, for the "expired" row of a decision no
# call ever collected (AuditEntry.expired_decision, ADR 0093).
_UNCOLLECTED_DECISION = {
    "accept": "approved",
    "deny": "rejected",
    "accept_all": "accepted_via_accept_all",
    "auto_accepted": "auto_accepted",
}


async def _resolve_decision(
    *,
    registry: PendingApprovalRegistry | None,
    dedupe_key: str,
    connector: str,
    tool: str,
    gate_kind: str,
    request_id: str,
    summary: str,
    tool_name: str,
    preview: dict[str, Any] | None,
    operation_key: str,
    ctx: ReviewContext,
    pii_forces_confirmation: list[str],
    pii_detected: bool,
    pii_categories: list[str],
    claude_reason: str,
    interact: Any,
) -> tuple[Any, Any, float | None, str, str, DenialFeedback, EarlierDecision | None, str, str]:
    """Shared plumbing for the review/popup gate branches: get a decision
    for this call, either by running ``interact`` (see each branch's own
    definition of it) directly, or -- when ``registry`` is not None --
    checking the decision ledger first, then registering (or coalescing
    onto) a pending approval and waiting up to ``registry.hold_window``.

    Returns ``(decision, rule_name, decided_at, decided_via, batch_id, feedback, earlier,
    approval_request_id, rule_source)``. ``rule_source`` is which rule list resolved an
    ``auto_accepted`` decision (``person``, ``organization``, ``token``) and ``""`` otherwise.
    ``decision`` is one of "accept"/"deny"/"accept_all"/"auto_accepted", or
    the module-level ``_PENDING`` sentinel -- in which case ``rule_name``
    is instead the ``PendingApproval`` the caller should build a pending
    result from (see each branch's own handling immediately after calling
    this). ``decided_at`` is None unless this decision came from the
    registry (either a ledger hit, or a live wait that resolved) -- the
    "no registry" / legacy path never had a separate decide-then-release
    split to time, so there is nothing new to report for it.
    ``decided_via``/``batch_id`` are "" unless the human decided this through the binder's batch decide
    endpoint -- see approvals.PendingApproval's own fields. ``feedback`` is
    the human's deny feedback (ADR 0083): empty unless ``decision`` is
    "deny" and the human gave some, and always empty on the no-registry
    path, which has no approval for a decide POST to attach it to.
    ``earlier`` is set only for a "deny" taken from the decision ledger --
    a decision made before this call, possibly for another session's
    identical call (ADR 0073) -- so the denial can say it was reused rather
    than decided now (ADR 0090). ``approval_request_id`` is the request_id of
    the call that created the approval this decision was made on -- this
    call's own for one it created, the original call's for a coalesced wait
    or a ledger hit -- and "" on the no-registry path; gated_call audits the
    outcome under it, so an approved re-issue shares its "approval_pending"
    row's request_id (ADR 0093).

    Raises approvals.IdenticalWriteAwaitingApprovalError, releasing nothing,
    for a write whose identical twin is still waiting on its own approval
    (ADR 0073) -- surfaced and audited exactly like
    TooManyPendingApprovalsError from the same call.
    """
    if registry is None:
        decision, rule_name = await interact(None)
        return decision, rule_name, None, "", "", DenialFeedback(), None, "", ""

    ledger_hit = registry.consume_ledger(dedupe_key)
    if ledger_hit is not None:
        earlier = None
        if ledger_hit.decision == "deny":
            earlier = EarlierDecision(
                age_seconds=time.time() - ledger_hit.decided_at,
                reuse_window_seconds=(
                    ledger_hit.expires_at - ledger_hit.decided_at if ledger_hit.expires_at is not None else None
                ),
            )
        return (
            ledger_hit.decision, ledger_hit.rule_name, ledger_hit.decided_at, ledger_hit.decided_via,
            ledger_hit.batch_id, ledger_hit.feedback, earlier, ledger_hit.request_id, ledger_hit.rule_source,
        )

    approval, created = registry.register_or_coalesce(
        dedupe_key=dedupe_key, connector=connector, tool=tool, gate_kind=gate_kind,
        request_id=request_id, summary=summary, tool_name=tool_name, preview=preview,
        operation_key=operation_key, review_ctx=ctx, pii_forces_confirmation=bool(pii_forces_confirmation),
        pii_detected=pii_detected, pii_categories=pii_categories, claude_reason=claude_reason,
        waiting=True,
    )
    # This call is now counted as a waiter on ``approval`` (waiting=True
    # above); release_waiter() below undoes that however the wait ends.
    try:
        if created:
            asyncio.ensure_future(_drive_interaction(registry, approval, interact))

        # Collapse the hold window to zero once this
        # principal already has something else waiting, rather than blocking
        # this call for the full window too -- see approvals.PendingApproval
        # Registry.has_other_live()'s own docstring.
        hold_window = registry.hold_window
        if registry.adaptive_hold and registry.has_other_live(approval.principal_id, approval.id):
            hold_window = 0.0

        decided = await registry.wait_async(approval, hold_window)
        if not decided:
            return _PENDING, approval, None, "", "", DenialFeedback(), None, approval.request_id, ""
        # Decided within the hold window: this call collects the outcome
        # directly, so a write is consumed exactly as a ledger hit would be,
        # and an identical write afterwards goes back through the gate
        # (ADR 0073). Done while still counted as a waiter, so no other call
        # can take the same write from the ledger in between.
        registry.mark_collected(approval)
    finally:
        registry.release_waiter(approval)
    feedback = approval.deny_feedback if approval.final_decision == "deny" else DenialFeedback()
    return (
        approval.final_decision, approval.final_rule_name, approval.decided_at, approval.decided_via,
        approval.batch_id, feedback, None, approval.request_id, approval.final_rule_source,
    )


async def _drive_interaction(registry: PendingApprovalRegistry, approval: PendingApproval, interact: Any) -> None:
    """Runs ``interact`` to completion in the background and finalizes
    ``approval`` with the result -- started once, by whichever call to
    _resolve_decision() actually created ``approval`` (a coalesced caller
    just awaits the same approval; it never starts a second one of these).
    Keeps running -- and this function keeps its promise to eventually call
    finalize() -- even after the original gated_call() invocation has long
    since returned an "approval_pending" result to Claude; that's the whole
    point."""
    try:
        decision, rule_name = await interact(approval)
    except Exception:
        logger.exception("Approval interaction for %s failed -- resolving as denied", approval.id)
        decision, rule_name = "deny", ""
        # Not the human's deny: whatever feedback a decide POST attached
        # does not describe this outcome, so the agent gets the default text.
        approval.deny_feedback = DenialFeedback()
    registry.finalize(approval.id, decision, rule_name)


def _pending_result(registry: PendingApprovalRegistry, approval: PendingApproval) -> dict[str, Any]:
    """The structured result gated_call() returns to Claude instead of
    blocking further.

    ``pending_count`` (this principal's own
    outstanding approvals, this one included) and ``binder_url`` (the
    ``/approvals`` list, not this one card's own link) let Claude tell a
    single stalled call apart from the case adaptive_hold above exists for --
    several independent gated calls already waiting on the same human. Past
    one, the message points at the binder and asks for the rest of this
    principal's independently-ready gated work to be issued before a single
    privacyfence_await_approval call collects every outstanding id, instead
    of relaying N separate links and awaiting them one at a time."""
    pending_count = len(registry.list_pending(principal_id=approval.principal_id))
    binder_url = registry.binder_url()
    if pending_count > 1 and binder_url:
        message = (
            f"This step needs a human's approval before it can proceed, and it is one of "
            f"{pending_count} approvals now waiting on the same human. Do not wait silently, "
            f"and do not relay these one at a time: reply to the user right now with the binder "
            f"url ({binder_url}) so they can review and decide the whole batch at once. Then "
            "issue whatever other gated calls are independently ready rather than deferring them, "
            "and call privacyfence_await_approval once with every outstanding approval_id "
            "(this one included) to wait for their decisions together."
        )
    else:
        message = (
            "This step needs a human's approval before it can proceed. Do not wait "
            "silently: reply to the user right now with this result's url so they can "
            "open it and decide, then call privacyfence_await_approval with this "
            "approval_id to wait for their decision (or, if you can schedule a "
            "follow-up check for later, do that instead of blocking here)."
        )
    return {
        "status": "approval_pending",
        "approval_id": approval.id,
        "url": registry.approval_url(approval.id),
        "expires_at": datetime.fromtimestamp(approval.expires_at, tz=timezone.utc).isoformat(),
        "pending_count": pending_count,
        "binder_url": binder_url,
        "message": message,
    }


def _pop_registry_expirations(registry: PendingApprovalRegistry | None) -> None:
    """Opportunistic TTL sweep -- called at the top of every gated_call()
    that has a registry, mirroring mcp_dispatch.McpDispatcher's own
    _prune_stale pattern rather than running on a background timer. Every
    approval this finds is audited as "expired": one still un-answered past
    its pending TTL (no decision means pending, then expired, which
    counts as denied), or one whose human decision no call ever collected
    (not a re-issued call through the ledger, not the original call within
    its hold window) before the ledger TTL ran out. A decided outcome that
    did reach a caller -- a replayed read included -- lapses silently, since
    its release is already audited (approvals.PendingApprovalRegistry.
    pop_expired_ledger_events(), ADR 0073)."""
    if registry is None:
        return
    # Each audit below runs inside agent_scope() of the identity the approval
    # captured when it was created: this sweep runs inside whatever unrelated
    # gated call happened to come next, and that call's agent is not the one
    # that made the request now expiring.
    for approval in registry.pop_expired_events():
        with agent_scope(approval.agent):
            _audit(
                created_at=approval.created_at, request_id=approval.request_id, connector=approval.connector,
                tool=approval.tool, tool_name=approval.tool_name, summary=approval.summary, sender="",
                decision="expired", auto_accept_rule="", pii_detected=approval.pii_detected,
                pii_categories=approval.pii_categories, claude_reason=approval.claude_reason,
            )
    for approval in registry.pop_expired_ledger_events():
        with agent_scope(approval.agent):
            _audit(
                created_at=approval.created_at, request_id=approval.request_id, connector=approval.connector,
                tool=approval.tool, tool_name=approval.tool_name, summary=approval.summary, sender="",
                decision="expired", auto_accept_rule=approval.final_rule_name,
                pii_detected=approval.pii_detected, pii_categories=approval.pii_categories,
                claude_reason=approval.claude_reason,
                # What the human decided and when, which nothing ever
                # collected (ADR 0093) -- without these the row reads the
                # same as a card nobody answered.
                decided_at=approval.decided_at,
                expired_decision=_UNCOLLECTED_DECISION.get(approval.final_decision or "", ""),
                # A deny nobody collected -- the normal case when the agent
                # learned of it through privacyfence_await_approval and never
                # re-issued. Records that feedback was given, never its text
                # (ADR 0084).
                deny_feedback=approval.deny_feedback if approval.final_decision == "deny" else None,
            )


def _on_rules_changed() -> None:
    """Subscribed to auto_accept.add_rules_changed_listener() at import
    time (below) -- the live half of the "was this covered by a rule created
    while it waited?" re-check (module docstring): any already-pending (not
    yet answered) approval that a rule/grant change now covers is resolved
    as auto_accepted immediately, without waiting for a human to open it,
    exactly like the description in approvals.PendingApprovalRegistry.
    reevaluate_all()'s own docstring. A no-op for a registry-less
    ApprovalUI (see approval_ui.py's deferred_registry docstring) -- there
    is never anything to reevaluate."""
    registry = _deferred_registry()
    if registry is None:
        return
    for approval in registry.reevaluate_all(_should_auto_accept):
        logger.info(
            "Pending approval %s auto-accepted after a rule changed: %s/%s rule=%r",
            approval.id, approval.connector, approval.tool, approval.final_rule_name,
        )


def _on_org_rules_changed() -> None:
    """Subscribed to ``org_rules.add_changed_listener`` (see ``_deferred_registry``): the
    organization's rules apply to every person, so every principal's pending cards are
    re-evaluated, each inside its own owner's principal scope."""
    registry = _deferred_registry()
    if registry is None:
        return
    for approval in registry.reevaluate_every_principal(_should_auto_accept):
        logger.info(
            "Pending approval %s auto-accepted after an organization rule changed: %s/%s rule=%r",
            approval.id, approval.connector, approval.tool, approval.final_rule_name,
        )


def _should_auto_accept(operation_key: str, ctx: ReviewContext) -> tuple[bool, str, str]:
    """The ``(ok, matched_rule, rule_source)`` shape ``approvals.PendingApprovalRegistry``'s
    re-evaluation expects -- a thin wrapper around ``_evaluate_auto_accept`` that drops its third
    (rule id) element."""
    ok, rule, _rule_id, source = _evaluate_auto_accept(operation_key, ctx)
    return ok, rule, source


def _evaluate_auto_accept(operation_key: str, ctx: ReviewContext) -> tuple[bool, str, str, str]:
    """Decide whether ``operation_key`` auto-accepts. Returns ``(auto_ok, matched_rule,
    matched_rule_id, rule_source)`` -- ``matched_rule``/``matched_rule_id`` are always the same value here:
    every rule, wherever it originated -- authored through Settings, the MCP bridge or the
    popup's own "Always allow" flow -- lives in the on-disk ``auto_accept:`` section, so there is
    exactly one rule list to check and its own ``.id`` (content-derived,
    ``policy.store.rule_id_for``) is the canonical id an audit entry records (ADR 0074). An empty
    ``matched_rule_id`` on an ``"auto_accepted"`` audit entry means the temp-accept grace window
    matched, not a rule row.

    Under a scoped token (ADR 0164) only the token's own rules count, and the temp-accept window
    is never consulted: a person's "Allow once" armed it for their own session, not for the token.

    An unscoped call checks the person's rules first, then the organization's, then the temp-accept
    window. ``rule_source`` is the list that matched (``person``, ``organization``, ``token``) and
    ``""`` for the temp-accept window or no match. Both lists are read once per call, so a change
    landing mid-call cannot mislabel the match.
    """
    scope = current_token_scope()
    if scope is None:
        lists: list[tuple[str, list[policy_engine.PolicyRule]]] = [
            ("person", _person_rules()), ("organization", _org_rules()),
        ]
    else:
        lists = [("token", _rules_in_scope(scope))]
    for source, rules in lists:
        try:
            matched = policy_engine.find_matching_rule(rules, operation_key, ctx)
        except Exception:
            logger.warning("Policy evaluation raised for op=%r", operation_key, exc_info=True)
            matched = None
        if matched is not None:
            return True, matched.id, matched.id, source
    if scope is None and is_temp_accepted(operation_key, temp_accept_key(operation_key, ctx)):
        return True, "session_temp_accept", "", ""
    return False, "", "", ""


def _person_rules() -> list[policy_engine.PolicyRule]:
    # A token-only rule (an administrator's upstream approval) is never a person's rule.
    return [
        rule for rule in get_policy_v2_store_rules()
        if rule.predicate not in policy_scopes.TOKEN_ONLY_PREDICATES
    ]


def _org_rules() -> list[policy_engine.PolicyRule]:
    return [
        rule for rule in org_rules.rules()
        if rule.predicate not in policy_scopes.TOKEN_ONLY_PREDICATES
    ]


def _rules_in_scope(scope: ScopedToken | None) -> list[policy_engine.PolicyRule]:
    """Every cached rule for an unscoped call (the person's, then the organization's); under a
    scoped token only the token's own rules (ADR 0164, ADR 0236), never the person's Auto-accept
    rules nor the organization's."""
    if scope is None:
        return _person_rules() + _org_rules()
    return scope.compiled_rules()


def rule_values(predicate: str, operation_key: str) -> list[str]:
    """The string values of the current call's rules that use ``predicate`` for ``operation_key``,
    deduplicated, in rule order. A connector uses it before gating to compute what a rule's selector
    compares against (for example the Gmail queries Gmail is asked to evaluate). Under a scoped
    token only the token's own rules are seen (ADR 0164)."""
    values: list[str] = []
    for rule in _rules_in_scope(current_token_scope()):
        if rule.predicate != predicate or operation_key not in rule.operations:
            continue
        for item in rule.value if isinstance(rule.value, list) else [rule.value]:
            if isinstance(item, str) and item and item not in values:
                values.append(item)
    return values


def _personal_data_rule(
    tool: str, operation_key: str, ctx: ReviewContext, content_reaches_result: bool = False,
) -> policy_engine.PolicyRule | None:
    """The token's own rule that covers this call, when the call is made with a scoped token that
    allows personal data for this tool: ``allow_personal_data_reads`` for a tool in
    ``PERSONAL_DATA_READ_TOOLS`` and for an inline call (``content_reaches_result``) of a tool in
    ``PERSONAL_DATA_INLINE_READ_TOOLS`` (ADR 0338), or ``allow_personal_data`` (ADR 0173) for a call
    of a tool in ``PERSONAL_DATA_RULE_TOOLS`` (ADR 0157) whose result does not carry the content. ``None`` for an unscoped call, a revoked token, a token without the
    matching flag, every other tool, or when no rule of the token matches. The inline-capable download
    tools are Drive files and Confluence attachments (ADR 0338, 0341)."""
    scope = current_token_scope()
    if scope is None or scope is REVOKED_SCOPE:
        return None
    if tool in PERSONAL_DATA_READ_TOOLS:
        allowed = scope.allow_personal_data_reads
    elif tool in PERSONAL_DATA_RULE_TOOLS and content_reaches_result:
        allowed = tool in PERSONAL_DATA_INLINE_READ_TOOLS and scope.allow_personal_data_reads
    elif tool in PERSONAL_DATA_RULE_TOOLS:
        allowed = scope.allow_personal_data
    else:
        return None
    if not allowed:
        return None
    rules = _rules_in_scope(scope)
    if not rules:
        return None
    try:
        return policy_engine.find_matching_rule(rules, operation_key, ctx)
    except Exception:
        logger.warning("Policy evaluation raised for op=%r", operation_key, exc_info=True)
        return None


def reads_only_inline_download(delivery: str) -> bool:
    """True when this call is made with a live scoped token that has allow_personal_data_reads but not
    allow_personal_data, and the approval was told the content comes back inline (ADR 0338, 0341)."""
    scope = current_token_scope()
    return (
        delivery == "inline_base64" and scope is not None and scope is not REVOKED_SCOPE
        and scope.allow_personal_data_reads and not scope.allow_personal_data
    )


def preflight_auto_accept(
    operation_key: str, args: dict, my_email: str = "", tool: str = "",
) -> tuple[str, str, str, str, str]:
    """Preflight counterpart of ``_evaluate_auto_accept`` above, backing
    ``privacyfence_check_policy``'s own prediction. Returns ``(verdict, matched_rule,
    matched_rule_id, reason, rule_source)`` -- ``matched_rule``/``matched_rule_id`` are the same value here for
    the same reason ``_evaluate_auto_accept`` above returns them equal. Under a scoped token it
    predicts from the token's rules alone, without the temp-accept window, as that function does.

    With ``tool`` set, a rule whose ``covered_tools`` leave ``tool`` out is not considered: tools
    can share an operation key (``slack_search_messages`` and ``slack_get_channel_history`` are both
    ``slack.read_messages``), and a read-only rule on that key can never accept the search, so it
    must not make the verdict ``unknown`` or be cited as a rule the call depends on.
    """
    scope = current_token_scope()

    def covering(rules: list[policy_engine.PolicyRule]) -> list[policy_engine.PolicyRule]:
        if not tool:
            return rules
        return [rule for rule in rules if tool in policy_describe.covered_tools(rule)]

    try:
        if scope is not None:
            verdict, rule_id, reason = policy_engine.preflight(
                covering(_rules_in_scope(scope)), operation_key, args, my_email=my_email,
                is_temp_accepted=None,
            )
            return verdict, rule_id, rule_id, reason, "token" if rule_id else ""
        # The person's rules (with the temp-accept window) win over the organization's.
        verdict, rule_id, reason = policy_engine.preflight(
            covering(_person_rules()), operation_key, args, my_email=my_email,
            is_temp_accepted=is_temp_accepted,
        )
        if verdict == "auto_accept":
            # The temp-accept window is a person's click, not a rule: no source.
            return verdict, rule_id, rule_id, reason, "" if rule_id == "session_temp_accept" else "person"
        org_verdict, org_rule_id, org_reason = policy_engine.preflight(
            covering(_org_rules()), operation_key, args, my_email=my_email, is_temp_accepted=None,
        )
    except Exception:
        logger.warning("Policy preflight raised for op=%r", operation_key, exc_info=True)
        return "requires_review", "", "", "", ""
    if org_verdict == "auto_accept":
        return org_verdict, org_rule_id, org_rule_id, org_reason, "organization"
    if "unknown" in (verdict, org_verdict):
        reasons = " ".join(r for r, v in ((reason, verdict), (org_reason, org_verdict)) if v == "unknown" and r)
        return "unknown", "", "", reasons, ""
    return verdict, rule_id, rule_id, reason, ""


# Set by web/mcp_dispatch.py's McpDispatcher.call() around a single
# dispatched request, for the duration of that request only, when the
# request came in on a Streamable HTTP session that called
# privacyfence_begin_unattended_session() and hasn't since called
# privacyfence_end_unattended_session() -- see unattended_scope() below and
# 5deef1d8:docs/TECHNICAL_REFERENCE.md's "Scheduled / unattended Cowork tasks"
# section. Deliberately NOT a module-level bool: a plain bool would be
# shared across every concurrent request on
# every session, but unattended mode is a per-session state (tracked in
# McpDispatcher._unattended_sessions, so "per session" already means
# "per scheduled run").
_unattended_ctx: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "privacyfence_unattended", default=False
)


# A short, non-reversible reference to the session the unattended flag came from, so a
# denial in the log can be matched to the start/end lines that set and cleared the flag
# without writing the session id itself into the audit trail. "" outside a dispatched call.
_unattended_session_ref_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "privacyfence_unattended_session_ref", default=""
)


def is_unattended() -> bool:
    return _unattended_ctx.get()


def session_ref(session_key: object) -> str:
    """A 12-hex-digit sha256 prefix of ``session_key``: stable for one session, safe to log."""
    return hashlib.sha256(str(session_key).encode("utf-8")).hexdigest()[:12]


class unattended_scope:  # noqa: N801 (context-manager-style name, like `freeze_time`)
    """Run the wrapped code with the unattended-session flag set to `enabled`.

    web/mcp_dispatch.py's McpDispatcher.call() wraps each dispatched ``call``
    request in this, based on whether the request's Streamable HTTP session
    is currently in an unattended session. gated_call() below is the only
    reader (via is_unattended()) -- no connector code needs to know this
    exists.
    """

    def __init__(self, enabled: bool, session: str = "") -> None:
        self._enabled = enabled
        self._session = session
        self._token: contextvars.Token | None = None
        self._session_token: contextvars.Token | None = None

    def __enter__(self) -> "unattended_scope":
        self._token = _unattended_ctx.set(self._enabled)
        self._session_token = _unattended_session_ref_ctx.set(self._session)
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._session_token is not None:
            _unattended_session_ref_ctx.reset(self._session_token)
        if self._token is not None:
            _unattended_ctx.reset(self._token)


# Every gated tool's ToolSpec declares a required "reason" param so Claude
# must state, in one sentence, why it's calling the tool -- enforced at the
# MCP schema
# level, not by convention. Carried the same way is_unattended() is: a
# contextvar set once, centrally, in web/mcp_dispatch.py's McpDispatcher.
# call() (which pops "reason" out of args before it reaches _dedupe_key --
# see that module's docstring on why args must stay retry-stable, and its
# own comment at the pop site), not threaded through all ~95 tool call
# sites individually. No connector method signature needs to change for
# this to work; gated_call() and every connector's _auto_audit() read it
# directly.
_reason_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "privacyfence_reason", default=""
)


def current_reason() -> str:
    return _reason_ctx.get()


class reason_scope:  # noqa: N801 (context-manager-style name, like `freeze_time`)
    """Run the wrapped code with Claude's stated reason for the current tool
    call available via current_reason(). Self-reported and unverified --
    see gated_call()'s claude_reason handling for why it must never be
    rendered or logged as fact."""

    def __init__(self, reason: str) -> None:
        self._reason = reason
        self._token: contextvars.Token | None = None

    def __enter__(self) -> "reason_scope":
        self._token = _reason_ctx.set(self._reason)
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._token is not None:
            _reason_ctx.reset(self._token)


_request_args_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "privacyfence_request_args", default=None
)


def current_request_args() -> str | None:
    """The canonical JSON of the agent's whole tool-call arguments, minus "reason", for the
    call in progress; None outside McpDispatcher.call (a direct gated_call in a test or a
    script)."""
    return _request_args_ctx.get()


class request_args_scope:  # noqa: N801 (context-manager-style name, like reason_scope)
    """Run the wrapped code with the agent's whole request available via
    current_request_args(). Frozen to a JSON string on entry, so a connector that mutates
    its own ``args`` dict cannot change what the approval is bound to (ADR 0175)."""

    def __init__(self, args: dict[str, Any]) -> None:
        self._json = json.dumps(args, sort_keys=True, default=str)
        self._token: contextvars.Token | None = None

    def __enter__(self) -> "request_args_scope":
        self._token = _request_args_ctx.set(self._json)
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._token is not None:
            _request_args_ctx.reset(self._token)


async def gated_call(
    *,
    connector: str,
    tool: str,
    tool_name: str,
    summary: str,
    sender: str,
    raw_data: Any,
    filtered_data: Any,
    gate: str = "review",         # "review" | "popup"
    preview: dict | None = None,  # fields shown in the review-gate dialog
    new_info: dict[str, str] | None = None,  # The "What will be provided to
        # Claude" card -- real (label, value) pairs a connector builds directly, e.g.
        # calendar_get_event_details's Attendees/Location/Description. Read-only
        # (gate="review") calls only, same reasoning as visibility below. Only consulted by
        # approval_window_html.py's layout="narrow"/"wide" rendering (falls back to a
        # visibility-derived summary when empty).
    preview_tables: list[dict] | None = None,  # WIDE right-pane preview, as
        # structured table(s) instead of a plain-text dump -- each dict is
        # {"caption": str (optional), "headers": [...], "rows": [[...], ...],
        # "footer": str (optional)}. For record/list-shaped "new" content with no
        # fixed field count (a Salesforce record's fields, search results, a
        # message list) -- see approval_window_html.py's _table_html. Valid on both
        # gate="review" and gate="popup" calls (e.g. drive_sheets_write_range's own
        # values-being-written table).
    preview_blocks: list[dict] | None = None,  # WIDE right-pane preview, as
        # an ordered list of {"type": "text"|"field"|"table", ...} blocks -- lets text
        # and tables interleave (e.g. Jira's Reporter field, then its Description
        # paragraph, then its Comments table), which details_text/preview_tables alone
        # can't express. Takes full precedence over both when given -- see
        # approval_window_html.py's build_preview_body_html. Valid on both gate="review"
        # and gate="popup" calls (e.g. jira_create_issue's own Description heading).
    table_only: bool = False,  # When True and preview_tables is non-empty,
        # the WIDE right pane shows *only* the table(s), not details_text too -- for tools
        # whose details_text is a full duplicate of the table's own data (a Salesforce
        # record's plain-text field dump, a Telegram message list) rather than genuinely
        # distinct content. details_text itself is untouched -- the PII scan's
        # default fallback still sees it in full. No effect when preview_blocks is set
        # (blocks already control exactly what renders, no separate "hide text" concept
        # needed) or when preview_tables is empty. Valid on both gate="review" and
        # gate="popup" calls.
    details_text: str = "",       # full text shown inline or via TextEdit
    pii_scan_text: str | None = None,  # content-only text for the PII scan; defaults to details_text
    write_content_scan_text: str | None = None,  # popup (write) gate only: the text the
        # informational write_content_flags scan reads; defaults to details. For a caller whose
        # details_text carries the user's own boilerplate next to Claude's drafted content (a
        # Gmail draft's appended signature, with the user's own phone number/address in it),
        # so that boilerplate doesn't flag every single draft.
    visibility: dict[str, str] | None = None,  # {label: "allow"|"redact"|"block"} -- the review
        # gate's "AI will receive" checklist, from privacy_filter.category_policy(). Read-only
        # (gate="review") calls only: a popup-gate write already shows exactly what's being sent,
        # since the human is looking at content Claude itself just drafted, not something read
        # from an external source and potentially filtered on the way in.
    content_kind: str = "generic",  # "generic" | "email" -- accepted but currently unused
        # by approval_window_html.py's rendering (see web_approval_ui.WebApprovalUI.show_read_popup's docstring);
        # threaded through from gmail.py. Read-only (gate="review") calls only, same
        # reasoning as visibility above -- a write is Claude's own drafted content, not
        # something this pane needs a per-surface reading affordance for.
    pdf_bytes: bytes = b"",  # Raw PDF bytes for an inline <embed> data URI (see
        # approval_window_html.py's build_preview_body_html), instead of the
        # "[binary content...]" placeholder text.
        # Read-only (gate="review") calls only. The caller (drive.py's _get_file_content) must
        # only ever pass this when category_policy(..., "file_content") == "allow" for the same
        # item -- exactly the one case where details_text/filtered_data's own content already
        # flows through unredacted -- so the human reviewer is never shown a rendered PDF that's
        # richer than what "AI will receive" already discloses Claude gets for this same call.
    preview_bytes: bytes = b"",  # Raw image bytes for an inline <img> data URI, instead of the
        # "[binary content...]" placeholder text or a plain metadata-only popup.
        # Unlike pdf_bytes, carries no AI-visibility parity constraint: only ever set by
        # download/upload-shaped tools (gmail_download_attachment, drive_download_file,
        # drive_upload_file) whose content never reaches Claude at all -- there's nothing an
        # "AI will receive" checklist could disclose for these calls to stay in parity with, so
        # the human reviewer can be shown the full image regardless of any category policy.
        # Valid on both gate="review" and gate="popup" calls (unlike pdf_bytes/content_kind/
        # visibility, which are read-only).
    preview_mime_type: str = "",  # MIME type for preview_bytes, e.g. "image/png" -- used to decide
        # whether approval_window_html.py can render it as an image at all before attempting to.
    upload_pii_scan_text: str | None = None,  # content-only text for a REAL PII scan on the popup
        # (write) direction -- unlike write_content_flags below, a match here forces the same
        # second "Are you sure?" confirmation the review-gate's pii_scan_text does. Only ever set
        # by drive_upload_file: see this function's module docstring for why that one write tool
        # (whose payload can be an arbitrary local file Claude never read) is a deliberate, narrow
        # exception to "writes don't get the real PII gate" -- every other popup-gate call must
        # leave this at its default.
    pii_already_reviewed: bool = False,  # Read-gate-only escape hatch from the PII confirmation
        # step (not from PII detection itself -- see module docstring's "second, narrower
        # exception" paragraph). Set only when the caller can prove nothing has touched this exact
        # content since PrivacyFence's own last write to it. Anything else -- no matching auto-
        # accept rule, a popup-gate write, upload_pii_scan_text -- is unaffected.
    content_reaches_result: bool = False,  # True when this call's result carries the content
        # itself (an inline download), so the token's allow_personal_data flag does not apply and
        # allow_personal_data_reads does (ADR 0157, 0338).
    my_email: str = "",
    my_account_id: str = "",
    session_created_ids: set | None = None,
    args: dict | None = None,
    delivery: str = "",  # "local_disk" | "inline_base64" | "staged_link" -- which
        # transport actually moved (or would move) this call's file bytes (ADR 0017), recorded
        # on the audit entry alongside the ordinary accept/deny decision. "" (every
        # non-download tool) means "not applicable" -- this is deliberately not inferred from anything else gated_
        # call already has, since only the three download/attachment tools know their own
        # delivery mode. See audit_log.AuditEntry.delivery's own docstring.
) -> Any:
    created_at = time.time()
    request_id = uuid.uuid4().hex[:12]
    timer = latency.StageTimer(request_id, connector, tool)
    operation_key = TOOL_TO_OPERATION.get(tool, f"{connector}.{tool}")
    # Set by web/mcp_dispatch.py's McpDispatcher.call() via reason_scope(),
    # from the mandatory "reason" param every gated ToolSpec now declares --
    # see gate.py's reason_scope docstring. Self-reported, never verified;
    # rendered as such (see approval_window_html.py's "Claude says" block).
    claude_reason = current_reason()

    ctx = ReviewContext(
        connector=connector,
        tool=tool,
        args=args or {},
        raw_data=raw_data,
        my_email=my_email,
        my_account_id=my_account_id,
        session_created_ids=session_created_ids or set(),
    )
    details = details_text or _default_details(raw_data)
    # No "PrivacyFence — " prefix here -- the "PrivacyFence" kicker line
    # directly above this title in approval_window_html.py already says that;
    # repeating it in the title itself would be redundant.
    popup_title = tool_name
    # NARROW/WIDE card-stack shape, keyed by tool name -- see _TOOL_LAYOUT's
    # own comment. Falls back to NARROW for any tool not yet in that table
    # (shouldn't happen -- it's kept exhaustive against every gated tool --
    # but a missing entry should degrade to the smaller shape, not raise).
    layout = _TOOL_LAYOUT.get(tool, NARROW)
    # Only the review (read) gate scans for PII -- see module docstring.
    # Run via asyncio.to_thread (the default pool, same as every
    # connector's own blocking I/O -- there's no popup-style latency
    # sensitivity here that would justify gate.py's own dedicated
    # _popup_executor): detect_pii_categories/scan_pii_for_audit scan the
    # full details/pii_scan_text synchronously, which measured ~80ms per
    # 1000 messages -- fine for one call, but run inline this used to block
    # every OTHER concurrently-dispatched request on the IPC server's
    # single event loop for that whole duration.
    if gate == "review":
        pii_scan_source = details if pii_scan_text is None else pii_scan_text
        pii_categories = await latency.to_thread(timer, "pii_scan", detect_pii_categories, pii_scan_source)
    else:
        pii_categories = []
    # A separate, deliberately weaker signal for the popup (write) gate:
    # the same local detector, run over Claude's own drafted content, but
    # informational only -- unlike pii_categories above, this never routes
    # through _confirm_pii_or_deny (there is no "possible PII flowed in
    # from an external source" here, so no second confirmation is owed),
    # is never folded into the audit log's pii_detected field (that field's
    # established meaning is specifically about the read-gate scan -- see
    # its docstring in audit_log.py), and renders in the popup with a
    # neutral/informational style, not the red tint+banner that implies a
    # confirmation is coming. Exists as its own signal rather than reusing
    # pii_categories's machinery.
    if gate == "popup":
        write_scan_source = details if write_content_scan_text is None else write_content_scan_text
        write_content_flags = await latency.to_thread(
            timer, "write_scan", detect_pii_categories, write_scan_source,
        )
    else:
        write_content_flags = []
    # The one deliberate exception to the comment above: drive_upload_file's
    # payload can be external content Claude never read (see module
    # docstring), so when it supplies upload_pii_scan_text this runs the same
    # real scan pii_categories does -- folded into pii_detected below and
    # routed through _confirm_pii_or_deny, unlike write_content_flags.
    if gate == "popup" and upload_pii_scan_text:
        upload_pii_categories = await latency.to_thread(
            timer, "upload_pii_scan", detect_pii_categories, upload_pii_scan_text,
        )
    else:
        upload_pii_categories = []
    # PII-refinement trial capture (opt-in, off by default -- see
    # pii_detector.is_pii_audit_match_details_enabled()). Mirrors
    # pii_categories/upload_pii_categories above exactly -- same source
    # text, same gate scoping -- just also carrying the matched text.
    # Computed separately, and only when the setting is on, so a default
    # install never runs this extra scan at all.
    pii_audit_matches: list[PIIAuditMatch]
    if gate == "review" and is_pii_audit_match_details_enabled():
        pii_audit_matches = await latency.to_thread(timer, "pii_audit_scan", scan_pii_for_audit, pii_scan_source)
    else:
        pii_audit_matches = []
    upload_pii_audit_matches: list[PIIAuditMatch]
    if gate == "popup" and upload_pii_scan_text and is_pii_audit_match_details_enabled():
        upload_pii_audit_matches = await latency.to_thread(
            timer, "upload_pii_audit_scan", scan_pii_for_audit, upload_pii_scan_text,
        )
    else:
        upload_pii_audit_matches = []
    # The value everything below actually branches on for "does PII force a
    # popup/confirmation". pii_categories itself (the raw detector result)
    # stays untouched so the audit log's pii_detected field below keeps
    # reporting what was genuinely found, regardless of whether the
    # confirmation step it would normally force got suppressed here.
    pii_forces_confirmation = [] if pii_already_reviewed else pii_categories
    # Single pair of values every audit() call below reads (via closure, not
    # as a parameter -- see audit()'s own body), mirroring pii_detected's
    # own "pii_categories or upload_pii_categories" combination above.
    # Mutually exclusive by construction: gate="review" only ever populates
    # the first of each pair, gate="popup" only the second.
    audit_pii_categories = pii_categories or upload_pii_categories
    audit_pii_matches = pii_audit_matches or upload_pii_audit_matches
    # Request fingerprint: "you've approved this exact (connector, tool,
    # summary) N times this week" -- read directly from the audit log.
    # recent_matches() is a full scan of the current week's JSONL file
    # (measured ~225ms at 50,000 rows), so -- unlike AuditLogger.record()'s
    # own small, established-precedent synchronous appends elsewhere in
    # this module -- it goes through asyncio.to_thread too, for the same
    # R9 reasoning as the PII scans above. get_audit_logger() itself is a
    # cheap singleton lookup, called synchronously first so only the actual
    # file scan runs on the thread.
    audit_logger = get_audit_logger()
    seen_count = await latency.to_thread(timer, "seen_count", audit_logger.recent_matches, connector, tool, summary)
    timer.log_if_slow()

    # The deferred-protocol registry, if the active ApprovalUI has one (see
    # this module's own docstring) -- None for a registry-less ApprovalUI.
    # ADR 0175: the connector's policy args leave out what is written (a Slack
    # message's text, a draft's body) and what a read pages over, so the key also holds
    # the agent's whole request and a digest of what the card showed. It hashes the
    # details_text argument, never the derived `details`, whose fallback can differ
    # between two identical calls. Computed unconditionally: both branches below need it.
    registry = _deferred_registry()
    dedupe_key = binding_key(
        connector, tool, request_args_json=current_request_args(), policy_args=args,
        card=card_digest(
            gate=gate, summary=summary, sender=sender, details_text=details_text,
            scan_text="\x00".join(t or "" for t in (pii_scan_text, upload_pii_scan_text, write_content_scan_text)),
            preview=preview, new_info=new_info, visibility=visibility,
            preview_tables=preview_tables, preview_blocks=preview_blocks, table_only=table_only,
            pdf_bytes=pdf_bytes, preview_bytes=preview_bytes, preview_mime_type=preview_mime_type,
            delivery=delivery,
        ),
    )
    _pop_registry_expirations(registry)

    # Every exit from this function -- including one triggered by an
    # exception nobody anticipated below (a popup call raising, a
    # rule-file write failing) -- must leave exactly one audit entry behind.
    # Without that guarantee, a call that visibly ran and got a real decision
    # from the user can still leave "no matching entry" in the log: a true
    # gap in the trust boundary this module exists to enforce. `audited`
    # tracks whether one of the normal decision branches below already wrote
    # one; the `finally` block below only steps in if none of them did.
    audited = False

    def audit(
        *, decision: str, auto_accept_rule: str, pii_detected: bool, decided_at: float | None = None,
        decided_via: str = "", batch_id: str = "", rule_id: str = "", deny_feedback: DenialFeedback | None = None,
        rule_source: str = "",
    ) -> None:
        nonlocal audited
        audited = True
        _audit(
            created_at=created_at, request_id=request_id, connector=connector, tool=tool,
            tool_name=tool_name, summary=summary, sender=sender,
            decision=decision, auto_accept_rule=auto_accept_rule, pii_detected=pii_detected,
            pii_categories=audit_pii_categories,
            pii_match_details=_pii_match_details_for_audit(audit_pii_matches, decision),
            claude_reason=claude_reason, decided_at=decided_at, delivery=delivery,
            decided_via=decided_via, batch_id=batch_id, rule_id=rule_id, deny_feedback=deny_feedback,
            rule_source=rule_source,
        )

    try:
        if pii_forces_confirmation or upload_pii_categories:
            personal_data_rule = _personal_data_rule(tool, operation_key, ctx, content_reaches_result)
            if personal_data_rule is not None:
                audit(
                    decision="auto_accepted", auto_accept_rule=personal_data_rule.id,
                    rule_id=personal_data_rule.id, pii_detected=True, rule_source="token",
                )
                logger.info(
                    "Auto-accepted with personal data: %s/%s rule=%r",
                    connector, tool, personal_data_rule.id,
                )
                return filtered_data

        auto_ok, matched_rule, matched_rule_id, matched_source = _evaluate_auto_accept(operation_key, ctx)

        if auto_ok and not pii_forces_confirmation and not upload_pii_categories:
            audit(
                decision="auto_accepted", auto_accept_rule=matched_rule, rule_id=matched_rule_id,
                pii_detected=bool(pii_categories) or bool(upload_pii_categories), rule_source=matched_source,
            )
            logger.info("Auto-accepted: %s/%s rule=%r", connector, tool, matched_rule)
            return filtered_data

        if gate == "review":
            # Every scope that plausibly contains this item, up front -- not just a single
            # top-priority hint with the "which one?" question deferred to a second dialog after
            # the click. Each becomes its own "Always allow" button in the popup (see
            # approval_window_html.py's _button_row_html); only ever 2+ entries for the connectors
            # whose read scopes overlap (a Drive file you own that's also in an approved folder,
            # say), at most 1 for every other operation.
            proposals = policy_propose.proposals_for(tool, ctx)
            accept_all_choices = [
                (str(i), policy_describe.button_label(p)) for i, p in enumerate(proposals)
            ]

            # Re-check up front: by the time we actually get here, a rule may
            # already cover this item -- created by another concurrently-
            # running approval's own "Always allow" (approvals are not
            # serialized; see the module docstring's re-check note).
            # An unreviewed PII match still overrides it either way --
            # pii_forces_confirmation, not pii_categories itself, since
            # pii_already_reviewed's own carve-out (see module docstring) is
            # unaffected by anything decided in the meantime.
            auto_ok, matched_rule, matched_rule_id, matched_source = _evaluate_auto_accept(operation_key, ctx)
            if auto_ok and not pii_forces_confirmation:
                audit(
                    decision="auto_accepted", auto_accept_rule=matched_rule, rule_id=matched_rule_id,
                    pii_detected=bool(pii_categories), rule_source=matched_source,
                )
                logger.info("Auto-accepted: %s/%s rule=%r", connector, tool, matched_rule)
                return filtered_data

            scope = current_token_scope()
            if scope is not None:
                # A scoped token is deny-only (ADR 0164): never a card, never
                # a pending approval -- the same point, for the same reason,
                # as the unattended denial below.
                _deny_scoped(audit, connector, tool, scope=scope, pii_categories=pii_forces_confirmation, ctx=ctx)
            elif is_unattended():
                # No rule matched, or one did but the PII gate still routed
                # this to a human (see module docstring) -- either way,
                # nobody's here to answer a popup. Fail this one step now,
                # synchronously, before any deferred-protocol registration:
                # an unattended session must never receive a pending result
                # either.
                _deny_unattended(audit, connector, tool, pii_categories=pii_forces_confirmation)

            async def _interact(approval: PendingApproval | None) -> tuple[str, str]:
                """The human interaction itself: show the card, force the PII
                confirmation if flagged, and -- if "Always allow" is clicked
                and confirmed -- create the rule right here (not deferred to
                whatever later observes the outcome, so a rule this creates
                covers other pending approvals immediately, per reevaluate_
                all()). Returns (decision, rule_name) -- rule_name is "" for
                a plain accept/deny, else the rule this call just created.
                Runs either awaited directly (registry is None, or the human
                decides within the hold window) or as a background task
                (approvals._drive_interaction) that outlives this specific
                gated_call() invocation -- see _resolve_decision.
                """
                extra = {"approval": approval} if approval is not None else {}
                d, ci = await _run_in_popup_executor(
                    show_read_popup, popup_title, preview or {}, details, accept_all_choices,
                    pii_forces_confirmation, visibility, claude_reason, seen_count, content_kind, pdf_bytes,
                    connector, preview_bytes, preview_mime_type, new_info=new_info,
                    preview_tables=preview_tables, preview_blocks=preview_blocks,
                    table_only=table_only, layout=layout, **extra,
                )
                if d in ("accept", "accept_all") and pii_forces_confirmation:
                    d = await _confirm_pii_or_deny(d, pii_forces_confirmation)
                if d == "accept_all":
                    # Which candidate was clicked -- see approval_window_html.py's
                    # bridge docstring. Bounds-checked rather than trusted:
                    # ci comes back from the popup's own JS bridge, so an
                    # out-of-range or missing index (shouldn't happen against
                    # the real button row, but not a contract this module
                    # needs to trust blindly) degrades to a plain accept
                    # rather than raising.
                    chosen = proposals[ci] if ci is not None and 0 <= ci < len(proposals) else None
                    if chosen is not None:
                        description = policy_describe.confirmation_text(chosen)
                        confirmed = await _run_in_popup_executor(show_rule_confirmation_popup, description)
                        if confirmed:
                            add_policy_v2_rules(policy_propose.rules_for_proposal(chosen))
                            return "accept_all", chosen.scope.predicate
                    # Cancelled rule creation — this item is still accepted, just once.
                    d = "accept"
                return d, ""

            (
                decision, rule_name, decided_at, decided_via, batch_id, feedback, earlier, approval_request_id,
                rule_source,
            ) = await _resolve_decision(
                registry=registry, dedupe_key=dedupe_key, connector=connector, tool=tool, gate_kind="review",
                request_id=request_id, summary=summary, tool_name=tool_name, preview=preview,
                operation_key=operation_key, ctx=ctx,
                pii_forces_confirmation=pii_forces_confirmation, pii_detected=bool(pii_categories),
                pii_categories=audit_pii_categories, claude_reason=claude_reason, interact=_interact,
            )
            # Every row from here on is about the approval's request, not
            # just this invocation: a coalesced wait or a ledger hit is
            # audited under the request_id its "approval_pending" row
            # carried (ADR 0093).
            request_id = approval_request_id or request_id
            if decision is _PENDING:
                pending_approval = rule_name  # see _resolve_decision's own docstring
                audit(decision="approval_pending", auto_accept_rule="", pii_detected=bool(pii_categories))
                raise ApprovalPending(_pending_result(
                    cast(PendingApprovalRegistry, registry),  # _resolve_decision returns _PENDING only when registry is not None (gate.py:481)
                    pending_approval,
                ))

            if decision == "auto_accepted":
                audit(
                    decision="auto_accepted", auto_accept_rule=rule_name, pii_detected=bool(pii_categories),
                    decided_at=decided_at, decided_via=decided_via, batch_id=batch_id,
                    rule_id=rule_name if rule_source else "", rule_source=rule_source,
                )
                logger.info(
                    "Pending approval auto-accepted after a rule changed: %s/%s rule=%r",
                    connector, tool, rule_name,
                )
                return filtered_data

            if decision == "deny":
                audit(
                    decision="rejected", auto_accept_rule="", pii_detected=bool(pii_categories),
                    decided_at=decided_at, decided_via=decided_via, batch_id=batch_id, deny_feedback=feedback,
                )
                raise GateDeniedError.by_user(feedback, earlier)

            if decision == "accept_all":
                audit(
                    decision="accepted_via_accept_all", auto_accept_rule=rule_name,
                    pii_detected=bool(pii_categories), decided_at=decided_at,
                    decided_via=decided_via, batch_id=batch_id,
                )
                logger.info("Always allow: created rule %r for %s", rule_name, operation_key)
                return filtered_data

            audit(
                decision="approved", auto_accept_rule="", pii_detected=bool(pii_categories), decided_at=decided_at,
                decided_via=decided_via, batch_id=batch_id,
            )
            return filtered_data

        else:
            # ── Popup gate: block and show the approval dialog for a write ───
            # No real PII scan here in general -- see module docstring: this
            # gate covers content Claude itself generated for an outbound
            # write, not personal data flowing in from an external source.
            # upload_pii_categories (computed above) is the one narrow
            # exception, drive_upload_file only.
            file_key = temp_accept_key(operation_key, ctx)
            # At most one entry -- no write operation has more than one scope proposal (see the
            # review branch's own comment above); kept as a list of the same shape so the
            # accept_all handling below reads identically to it.
            proposals = policy_propose.proposals_for(tool, ctx)
            accept_all_choices = [
                (str(i), policy_describe.button_label(p)) for i, p in enumerate(proposals)
            ]

            # Same race as the review branch above: a rule may already cover
            # this by the time we get here.
            auto_ok, matched_rule, matched_rule_id, matched_source = _evaluate_auto_accept(operation_key, ctx)
            if auto_ok and not upload_pii_categories:
                audit(
                    decision="auto_accepted", auto_accept_rule=matched_rule, rule_id=matched_rule_id,
                    pii_detected=False, rule_source=matched_source,
                )
                logger.info("Auto-accepted: %s/%s rule=%r", connector, tool, matched_rule)
                return filtered_data

            scope = current_token_scope()
            if scope is not None:
                _deny_scoped(audit, connector, tool, scope=scope, pii_categories=upload_pii_categories)
            elif is_unattended():
                _deny_unattended(audit, connector, tool, pii_categories=upload_pii_categories)

            async def _interact(approval: PendingApproval | None) -> tuple[str, str]:
                """Write-gate counterpart to the review branch's own
                _interact -- see that one's docstring."""
                extra = {"approval": approval} if approval is not None else {}
                d, ci = await _run_in_popup_executor(
                    show_popup, popup_title, preview or {}, details, file_key is not None,
                    claude_reason, write_content_flags, seen_count, connector,
                    accept_all_choices, preview_bytes, preview_mime_type,
                    preview_tables=preview_tables, preview_blocks=preview_blocks,
                    table_only=table_only, layout=layout,
                    # upload_forced selects the distinct "write-forced" PII card (see
                    # show_popup's own docstring) -- upload_pii_categories is only
                    # ever non-empty for drive_upload_file's real PII match, the one write
                    # call that forces the same second confirmation the read side gets.
                    upload_forced=bool(upload_pii_categories),
                    # Selects the card's own "Effect" row -- the sentence naming what
                    # this write changes and whether it can be taken back. See
                    # write_effects.py.
                    tool=tool,
                    **extra,
                )
                if d in ("accept", "accept_all") and upload_pii_categories:
                    d = await _confirm_pii_or_deny(d, upload_pii_categories)
                if d == "accept_all":
                    # See the review branch's matching comment above --
                    # bounds-checked against the popup's own JS bridge
                    # rather than trusted; shouldn't happen against the real
                    # window (the Always-allow button only renders when
                    # accept_all_choices was non-empty), but degrades to a
                    # plain accept rather than falling through to "denied"
                    # below if it somehow does.
                    chosen = proposals[ci] if ci is not None and 0 <= ci < len(proposals) else None
                    if chosen is None:
                        d = "accept"
                    else:
                        description = policy_describe.confirmation_text(chosen)
                        confirmed = await _run_in_popup_executor(show_rule_confirmation_popup, description)
                        if confirmed:
                            add_policy_v2_rules(policy_propose.rules_for_proposal(chosen))
                            return "accept_all", chosen.scope.predicate
                        # Cancelled rule creation — this item is still accepted, just once.
                        d = "accept"
                return d, ""

            (
                decision, rule_name, decided_at, decided_via, batch_id, feedback, earlier, approval_request_id,
                rule_source,
            ) = await _resolve_decision(
                registry=registry, dedupe_key=dedupe_key, connector=connector, tool=tool, gate_kind="popup",
                request_id=request_id, summary=summary, tool_name=tool_name, preview=preview,
                operation_key=operation_key, ctx=ctx,
                pii_forces_confirmation=upload_pii_categories, pii_detected=bool(upload_pii_categories),
                pii_categories=audit_pii_categories, claude_reason=claude_reason, interact=_interact,
            )
            # Every row from here on is about the approval's request, not
            # just this invocation: a coalesced wait or a ledger hit is
            # audited under the request_id its "approval_pending" row
            # carried (ADR 0093).
            request_id = approval_request_id or request_id
            if decision is _PENDING:
                pending_approval = rule_name  # see _resolve_decision's own docstring
                audit(decision="approval_pending", auto_accept_rule="", pii_detected=bool(upload_pii_categories))
                raise ApprovalPending(_pending_result(
                    cast(PendingApprovalRegistry, registry),  # _resolve_decision returns _PENDING only when registry is not None (gate.py:481)
                    pending_approval,
                ))

            if decision == "auto_accepted":
                audit(
                    decision="auto_accepted", auto_accept_rule=rule_name, pii_detected=False, decided_at=decided_at,
                    decided_via=decided_via, batch_id=batch_id,
                    rule_id=rule_name if rule_source else "", rule_source=rule_source,
                )
                return filtered_data

            if decision == "accept_all":
                audit(
                    decision="accepted_via_accept_all", auto_accept_rule=rule_name,
                    pii_detected=bool(upload_pii_categories), decided_at=decided_at,
                    decided_via=decided_via, batch_id=batch_id,
                )
                logger.info("Always allow: created rule %r for %s", rule_name, operation_key)
                return filtered_data

            if decision == "accept":
                if file_key is not None:
                    # Eligible for the same-file grace window (see module
                    # docstring) -- a plain Allow once on one of these
                    # operations arms it, so Claude's follow-up calls
                    # against this same file don't reprompt for the next
                    # 5 minutes.
                    register_temp_accept(operation_key, file_key)
                    audit(
                        decision="accepted_via_temp_session", auto_accept_rule="session_temp_accept",
                        pii_detected=bool(upload_pii_categories), decided_at=decided_at,
                        decided_via=decided_via, batch_id=batch_id,
                    )
                    logger.info(
                        "Allow once (also armed 5 min grace window): op=%s file=%s (%s, %s)",
                        operation_key, file_key, connector, tool,
                    )
                else:
                    audit(
                        decision="approved", auto_accept_rule="", pii_detected=bool(upload_pii_categories),
                        decided_at=decided_at, decided_via=decided_via, batch_id=batch_id,
                    )
                return filtered_data

            audit(
                decision="rejected", auto_accept_rule="", pii_detected=bool(upload_pii_categories),
                decided_at=decided_at, decided_via=decided_via, batch_id=batch_id, deny_feedback=feedback,
            )
            raise GateDeniedError.by_user(feedback, earlier)
    except asyncio.CancelledError:
        # The MCP client gave up on this request -- its request task gets
        # cancelled when the Streamable HTTP connection drops, most often
        # because it timed out (see web/mcp_dispatch.py's McpDispatcher.
        # call() CancelledError handling). An expected, named outcome, not
        # a bug, so it gets its own decision rather than falling through
        # to the generic "error" fallback below. If this fires while still
        # waiting on a popup, the card itself can't be closed this way and
        # stays open -- this entry is still the accurate record of what
        # Claude received: nothing, because nothing was waiting anymore by
        # the time (if ever) a human answered it.
        audit(
            decision="cancelled", auto_accept_rule="",
            pii_detected=bool(pii_categories or upload_pii_categories),
        )
        raise
    finally:
        if not audited:
            logger.error(
                "gated_call for %s/%s (request %s) exited without recording a decision "
                "-- recording a fallback 'error' entry so the audit trail has no silent gap",
                connector, tool, request_id,
            )
            audit(decision="error", auto_accept_rule="", pii_detected=bool(pii_categories or upload_pii_categories))


async def propose_policy_change(
    *,
    operation: str,        # "add" | "update" | "remove"
    reason: str,
    rule_id: str = "",
    group: str = "",
    value: Any = None,
    verbs: list[str] | None = None,
) -> dict[str, Any]:
    """The MCP bridge's one rule-writing path. Writes go straight into the on-disk
    ``auto_accept:`` section (``auto_accept.add_policy_v2_rules``/``remove_policy_v2_rule``). Blocks on ``show_rule_confirmation_popup()``, and is
    refused outright (``GateDeniedError``) in an unattended session, since a config change always
    needs a human present.

    ``group`` is one of ``policy.catalogue.scope_catalogue()``'s own ids -- also what
    ``privacyfence_list_policy``'s own ``scope_groups`` lists, so a model can discover which groups
    exist and which verbs each one governs before proposing anything. ``rule_id`` is one of
    ``privacyfence_list_policy``'s own rule ids: required for ``remove``, and for ``update`` names
    the existing rule being replaced (removed, then re-added under the new ``group``/``value``/
    ``verbs`` -- the same "narrowing is always remove-and-re-add-narrower" posture
    the Auto-accept Settings page's rule removal follows,
    since v2 rules are additive-only by construction).

    Raises ``ValueError`` -- before any popup is shown -- for an unknown ``rule_id``, or for a
    ``group``/``verbs`` combination that derives no operation key at all: a verb the scope type
    named by ``group`` cannot govern, or a value-needing group given none. This is write-time
    validation: a rule the UI cannot render or remove is refused here rather than silently
    persisted.

    Refused first of all (``GateDeniedError``) under a scoped token (ADR 0164), before any
    validation, so a scoped client learns nothing about the person's rules from it.
    """
    scope = current_token_scope()
    if scope is not None:
        # Defence in depth: the tool is not offered to a scoped token.
        _audit(
            created_at=time.time(), request_id=uuid.uuid4().hex[:12], connector="policy", tool="",
            tool_name="", summary=f"Policy change refused for scoped token {scope.label!r}", sender="",
            decision="denied_scoped_token", auto_accept_rule="", pii_detected=False, claude_reason=reason,
        )
        raise GateDeniedError("Request denied: a scoped token cannot change PrivacyFence's rules.")

    if operation not in ("add", "update", "remove"):
        raise ValueError(f"Unknown operation: {operation!r}")

    existing_rows = get_policy_rows()
    existing_by_id = {row.id: row for row in existing_rows}
    if rule_id and rule_id not in existing_by_id and any(row.id == rule_id for row in org_rules.rows()):
        raise ValueError(
            "That rule is set by your organization; only an administrator can change it on the Admin page."
        )

    new_rules: list[policy_engine.PolicyRule] = []
    if operation == "remove":
        if rule_id not in existing_by_id:
            raise ValueError(f"Unknown rule id: {rule_id!r}. Call privacyfence_list_policy first.")
        description = f"Remove auto-accept rule: {policy_describe.row_sentence(existing_by_id[rule_id])}"
    else:
        if operation == "update" and rule_id not in existing_by_id:
            raise ValueError(f"Unknown rule id: {rule_id!r}. Call privacyfence_list_policy first.")
        verb_enums = policy_catalogue.parse_verbs(verbs or [])
        if not verb_enums:
            raise ValueError(f"verbs must include at least one real verb name, got {verbs!r}")
        new_rules = policy_catalogue.rules_for_catalogue_entry(group, value, verb_enums)
        if not new_rules:
            raise ValueError(
                f"group {group!r} cannot govern verb(s) {[v.value for v in verb_enums]!r} -- see "
                "privacyfence_list_policy's scope_groups for which verbs each group governs, or "
                "which ones need a value."
            )
        verb = "Update" if operation == "update" else "Add"
        base_rows = (
            policy_scope_rows.remove_row(existing_rows, rule_id) if operation == "update" else existing_rows
        )
        landed_rows, landed_ids = policy_scope_rows.add_rules(base_rows, new_rules)
        landed_by_id = {row.id: row for row in landed_rows}
        description = f"{verb} auto-accept rule: " + "; ".join(
            policy_describe.row_sentence(landed_by_id[row_id]) for row_id in landed_ids
        )

    created_at = time.time()
    request_id = uuid.uuid4().hex[:12]
    summary = f"Proposed {operation} (policy): {description}"

    if is_unattended():
        _audit(
            created_at=created_at, request_id=request_id, connector="policy", tool="",
            tool_name="", summary=summary, sender="", decision="denied_unattended",
            auto_accept_rule="", pii_detected=False, claude_reason=reason,
        )
        raise GateDeniedError(
            "Request denied: this connection is in an unattended session, so a config change "
            "can't be confirmed without a human present."
        )

    # ``sensitive=True``: unlike the "Always allow" dialog this shares a
    # renderer with, nothing gated this one first -- there is no card in
    # front of it, so confirming it is the whole gate on a rule that
    # decides what auto-accepts from here on. That is what
    # web/routes_settings.py's ``_SENSITIVE_ACTIONS`` names, and the
    # flag is what gets this dialog held to the same two checks. See
    # approvals.PendingApprovalRegistry.register_confirm.
    confirmed = await _run_in_popup_executor(
        show_rule_confirmation_popup, description, sensitive=True,
    )

    if not confirmed:
        _audit(
            created_at=created_at, request_id=request_id, connector="policy", tool="",
            tool_name="", summary=summary, sender="", decision="rejected",
            auto_accept_rule="", pii_detected=False, claude_reason=reason,
        )
        # A confirm dialog's Cancel carries no feedback (out of scope for
        # ADR 0083), but still gets the clearer default text.
        raise GateDeniedError.by_user(DenialFeedback())

    if operation == "remove":
        changed = remove_policy_v2_rule(rule_id)
        affected_ids = [rule_id]
    else:
        removed = remove_policy_v2_rule(rule_id) if operation == "update" else False
        row_ids = policy_row_ids_for(new_rules)
        added = add_policy_v2_rules(new_rules)
        changed = removed or added
        affected_ids = row_ids

    applied_decision = (
        "policy_rule_removed_via_bridge_proposal" if operation == "remove"
        else "policy_rule_changed_via_bridge_proposal"
    )
    decision = applied_decision if changed else "policy_bridge_proposal_no_op"

    _audit(
        created_at=created_at, request_id=request_id, connector="policy", tool="",
        tool_name="", summary=summary, sender="", decision=decision,
        auto_accept_rule=",".join(affected_ids), pii_detected=False, claude_reason=reason,
    )
    logger.info(
        "Bridge-proposed policy %s confirmed%s: %s",
        operation, " and applied" if changed else " but was a no-op", description,
    )
    return {"confirmed": True, "changed": changed, "description": description, "rule_ids": affected_ids}


def _deny_unattended(audit, connector: str, tool: str, *, pii_categories: list[str]) -> None:
    """Fail-fast path for unattended sessions: same outcome as a human
    clicking Deny, minus the popup nobody's there to answer -- see
    unattended_scope() above and 5deef1d8:docs/TECHNICAL_REFERENCE.md's
    "Scheduled / unattended Cowork tasks" section.

    Always raises; the "-> None" return type documents that this never
    returns a decision to act on, only ever exits via exception.
    """
    audit(decision="denied_unattended", auto_accept_rule="", pii_detected=bool(pii_categories))
    logger.warning(
        "Unattended session: denying %s/%s without prompting for principal %s (session ref %s) "
        "-- no auto-accept rule matched%s",
        connector, tool, current_principal().id, _unattended_session_ref_ctx.get() or "-",
        " (or the PII gate overrode one that did)" if pii_categories else "",
    )
    if pii_categories:
        raise GateDeniedError(_pii_denial_text("this connection is in an unattended session", pii_categories))
    raise GateDeniedError(
        "Request denied: this connection is in an unattended session and no auto-accept rule "
        "matches this call, so it can't be approved without a human present."
    )


def _pii_denial_text(who: str, pii_categories: list[str]) -> str:
    """The refusal text when the PII scan, not a missing rule, stopped a call that cannot get a
    human's confirmation. Names the categories found (never the matched text), so a rule that does
    cover the call is not blamed, and says which tools a scoped token's personal-data allowance
    can lift this for (ADR 0157, 0173, 0341, and ``allow_personal_data_reads`` for reads and inline downloads)."""
    return (
        f"Request denied: {who} and the result holds personal data ({', '.join(sorted(set(pii_categories)))}), "
        "which needs a person's confirmation even when a rule covers the call. A scoped token's "
        "personal-data allowances lift this only for Gmail message and thread reads, Slack channel, "
        "thread and search reads, Drive file content reads, Drive file version reads, Sheets value reads, "
        "Drive file and Confluence attachment downloads, exports and page uploads."
    )


def _assets_schema_detail(scope: ScopedToken, ctx: ReviewContext) -> str:
    """For a refused Assets call: the schema ids of the objects it touched and the ones the token's
    schema rules allow, so a mismatch is visible in the log. ``""`` when nothing applies."""
    items = ctx.raw_data if isinstance(ctx.raw_data, list) else [ctx.raw_data]
    touched = sorted({str(getattr(i, "schema_id", "") or "") for i in items if i is not None})
    allowed = sorted({
        str(v) for rule in _rules_in_scope(scope)
        if rule.predicate in ("approved_schema_ids", "approved_schema_ids_all_results")
        for v in (rule.value if isinstance(rule.value, list) else [rule.value])
    })
    return f"; object schema ids {touched or 'none'}, token's allowed schema ids {allowed or 'none'}"


def _note_scoped_denial(scope: ScopedToken, tool: str) -> None:
    """Record a refusal for the token's last-denied line on Settings (ADR 0206). Never raises."""
    store = current_store()
    if store is None or scope is REVOKED_SCOPE:
        return
    try:
        store.note_denial(scope, tool)
    except Exception:  # the refusal itself must go out unchanged
        logger.warning("Could not record a scoped token denial for %s", scope.id, exc_info=True)


def _deny_scoped(
    audit, connector: str, tool: str, *, scope: ScopedToken, pii_categories: list[str],
    ctx: ReviewContext | None = None,
) -> None:
    """Fail-fast path for a call made with a scoped token (ADR 0164) that none of the token's
    rules auto-accepted (or that the PII gate routed to a human anyway): denied at once, before
    any card or pending approval, like ``_deny_unattended``. Logs the token's id, never its
    secret. Always raises."""
    audit(decision="denied_scoped_token", auto_accept_rule="", pii_detected=bool(pii_categories))
    _note_scoped_denial(scope, tool)
    detail = _assets_schema_detail(scope, ctx) if connector == "assets" and ctx is not None else ""
    logger.warning(
        "Scoped token %s: denying %s/%s without prompting -- none of its rules matched%s%s",
        scope.id, connector, tool, " (or the PII gate overrode one that did)" if pii_categories else "", detail,
    )
    if pii_categories:
        raise GateDeniedError(_pii_denial_text("this call uses a scoped token", pii_categories))
    raise GateDeniedError(
        "Request denied: this call uses a scoped token, and none of the token's rules covers it."
    )


def audit_scoped_refusal(connector: str, tool: str, scope: ScopedToken, summary: str) -> None:
    """The audit row for a scoped-token call refused before it reached any gate (a tool outside
    the token's tools, or a revoked token -- web/routes_mcp.py). The agent fields, filled from
    ``current_agent()``, name the token (ADR 0164); ``scope`` is logged by id, never a secret."""
    logger.warning("Scoped token %s: refused %s/%s -- %s", scope.id, connector, tool, summary)
    _note_scoped_denial(scope, tool)
    _audit(
        created_at=time.time(), request_id=uuid.uuid4().hex[:12], connector=connector, tool=tool,
        tool_name="", summary=summary, sender="", decision="denied_scoped_token",
        auto_accept_rule="", pii_detected=False, claude_reason=current_reason(),
    )


def is_gated_upstream_tool(tool: str) -> bool:
    """Whether ``tool`` is a declared upstream tool whose gate is ``review`` or ``popup`` -- decided
    from the declaration table, never from a name prefix."""
    operation = TOOL_TO_OPERATION.get(tool)
    return (
        operation is not None
        and operation in policy_scopes.UPSTREAM_DECLARATIONS
        and TOOL_TO_GATE.get(tool) in ("review", "popup")
    )


def check_scoped_upstream_approval(connector: str, tool: str, args: dict) -> None:
    """Refuse, before anything is forwarded, a scoped-token call of a gated upstream tool that none
    of the token's rules covers (no approval, or the operator's declaration changed since). Does
    nothing for an unscoped call or any other tool. A revoked token fails closed."""
    scope = current_token_scope()
    if scope is None or not is_gated_upstream_tool(tool):
        return
    if scope is not REVOKED_SCOPE:
        verdict = preflight_auto_accept(TOOL_TO_OPERATION[tool], args, tool=tool)[0]
        if verdict == "auto_accept":
            return
    audit_scoped_refusal(connector, tool, scope, "No approval for this upstream tool in this token")
    raise GateDeniedError(
        f"Request denied: this token has no administrator approval for {tool}, "
        "or the server's declaration of it changed after the token was created."
    )


def _pii_match_details_for_audit(matches: list[PIIAuditMatch], decision: str) -> str:
    """Build the audit log's pii_match_details field (see AuditEntry's own
    docstring in audit_log.py for the full contract). ``matches`` is already
    [] whenever pii_detection.audit_match_details is off or nothing was
    detected -- see gated_call's pii_audit_matches/upload_pii_audit_matches
    -- so this function doesn't need to check that setting itself.

    A request that never actually released its content (``decision`` isn't
    one of APPROVED_LIKE_DECISIONS -- rejected, denied_unattended, error)
    gets a fixed placeholder, never the matched text: nothing was gained by
    showing the content to Claude/the destination in that case, so there's
    nothing to gain from recording it here either, only cost. Otherwise:
    one "<category>: <text>" entry per distinct category, text taken from
    the first match of that category (further occurrences of the same
    category in one item aren't materially more informative) and redacted
    per pii_detector.describe_match_for_audit() for value-bearing
    categories.
    """
    if not matches:
        return ""
    if decision not in APPROVED_LIKE_DECISIONS:
        return "User confirmed: details hidden"
    seen: set[str] = set()
    parts: list[str] = []
    for m in matches:
        if m.category in seen:
            continue
        seen.add(m.category)
        parts.append(f"{m.category}: {describe_match_for_audit(m.category, m.text)}")
    return "; ".join(parts)


async def _confirm_pii_or_deny(decision: str, pii_categories: list[str]) -> str:
    """Extra gate for content the PII detector flagged: forces one more
    explicit confirmation on top of the popup's own Allow once/Always allow,
    declining which is treated as a deny of the whole request."""
    confirmed = await _run_in_popup_executor(show_pii_confirmation_popup, pii_categories)
    return decision if confirmed else "deny"


def _default_details(raw_data: Any) -> str:
    try:
        if hasattr(raw_data, "__dict__"):
            return json.dumps(raw_data.__dict__, default=str, indent=2, ensure_ascii=False)
        return json.dumps(raw_data, default=str, indent=2, ensure_ascii=False)
    except Exception:
        return str(raw_data)


def _audit(
    *, created_at, request_id, connector, tool, tool_name, summary, sender, decision, auto_accept_rule,
    pii_detected=False, pii_categories=None, pii_match_details="", claude_reason="", decided_at=None,
    delivery="", decided_via="", batch_id="", rule_id="", deny_feedback: DenialFeedback | None = None,
    expired_decision="", rule_source="",
) -> None:
    feedback = deny_feedback if deny_feedback is not None else DenialFeedback()
    if decision in APPROVED_LIKE_DECISIONS:
        # Whatever this call now hands out (a staged download link) is
        # attributed to this request -- see audit_log.released_request_scope.
        set_released_request_id(request_id)
    try:
        get_audit_logger().record(AuditEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            week=current_week(),
            request_id=request_id,
            connector=connector,
            tool=tool,
            tool_name=tool_name,
            summary=summary,
            sender=sender,
            decision=decision,
            auto_accept_rule=auto_accept_rule,
            latency_seconds=time.time() - created_at,
            pii_detected=pii_detected,
            pii_categories=pii_categories or [],
            pii_match_details=pii_match_details,
            claude_reason=claude_reason,
            delivery=delivery,
            # Set only when this decision came from the deferred-approval
            # ledger (a real human click that happened separately from --
            # and possibly long after -- the invocation now releasing on the
            # strength of it) or a live rules-changed auto-resolution while
            # genuinely pending. Empty for the ordinary decided-inline case,
            # where "when the human decided" and "when this entry was
            # written" are the same instant and a second timestamp would say
            # nothing new.
            decided_at=(
                datetime.fromtimestamp(decided_at, tz=timezone.utc).isoformat() if decided_at else ""
            ),
            # decided_via/batch_id: "" unless this decision was released through the binder's
            # batch decide endpoint -- see approvals.PendingApproval's own
            # fields and LedgerHit's own docstring for how they get here.
            decided_via=decided_via,
            batch_id=batch_id,
            # See AuditEntry.rule_id's own docstring. Set only by the
            # "auto_accepted" audit() calls above that resolved a canonical id; every other
            # decision keeps the default.
            rule_id=rule_id,
            allowed_by=allowed_by_for(decision, rule_source),
            # ADR 0084: that a deny carried feedback, never the note's text.
            deny_intent=feedback.intent,
            deny_note_chars=len(feedback.note),
            expired_decision=expired_decision,
        ))
    except Exception as exc:
        logger.warning("Audit log write failed: %s", exc)
