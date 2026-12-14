"""Unit tests for privacyfence.gate.gated_call — the single choke point every
tool call passes through (auto-accept check -> popup -> audit log).

These tests stub out the popup functions (``gate.show_popup``/``gate.
show_read_popup``, which delegate to whichever ``ApprovalUI`` is current,
i.e. ``WebApprovalUI``) and the auto-accept decision (``gate._evaluate_auto_accept``
itself, monkeypatched directly -- see ``FakeEvaluator`` below) so the state
machine can be exercised deterministically, without spawning a real approval
surface. The one invariant that matters more than any individual branch:
gated_call must never return raw_data when filtered_data differs from it --
that's the actual privacy boundary.

This module is cross-checked against the
full gate/policy matrix (auto->allowed, review->Allow/Deny, review+PII->Proceed/
Cancel, popup/write->Allow/Deny, "Always allow"->proposed rule, matching/non-
matching rule, unattended allowed/forbidden) and covers
nearly all of it.
One matrix item is deliberately *not* asserted anywhere in this file: "policy
denial happens before connector execution." gated_call() itself never holds a
reference to a connector's provider client -- for a popup-gated write, the
calling connector method (e.g. GmailConnector._create_draft) always structures
its own code as ``await gated_call(...)`` followed by the real provider call,
so a raised denial (this file's own ``test_deny_raises_and_audits_rejected``
cases) already prevents that second line from ever running, by ordinary
Python control flow -- there is no separate flag or callback for this module
to intercept. The connector-side half of that proof (the provider client mock
asserted ``.assert_not_called()`` after a denial) lives in
``tests/unit/connectors/*.py`` instead, one assertion per write tool, since
that's the only layer that actually holds a reference to the client to make
the assertion against.
"""
from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import threading
import time
from types import SimpleNamespace
from typing import Sequence
from unittest.mock import MagicMock

import pytest
import yaml

from privacyfence import approval_ui, auto_accept, gate, org_rules, paths, scoped_tokens, secure_files
from privacyfence.auto_accept import ReviewContext
from privacyfence.approvals import ApprovalPending, IdenticalWriteAwaitingApprovalError, PendingApprovalRegistry
from privacyfence.audit_log import get_audit_logger, init_audit_logger
from privacyfence.connectors.gmail import GmailConnector
from privacyfence.connectors.grist import GristConnector
from privacyfence.connectors.salesforce import SalesforceConnector
from privacyfence.connectors.slack import SlackConnector
from privacyfence.deny_feedback import DenialFeedback, EarlierDecision, denial_message
from privacyfence.gmail_client import GmailMessage, SendAsAlias
from privacyfence.grist_client import GristColumn
from privacyfence.salesforce_client import SalesforceField
from privacyfence.pii_detector import init_pii_detection
from privacyfence.principal import Principal, current_principal, principal_scope
from privacyfence.policy import catalogue as policy_catalogue
from privacyfence.policy import describe as policy_describe
from privacyfence.policy import propose as policy_propose
from privacyfence.policy import scope_rows
from privacyfence.policy import store as policy_store
from privacyfence.policy.engine import PolicyRule
from privacyfence.policy.registry import TOOL_REGISTRY, Verb
from privacyfence.scoped_tokens import ScopedToken
from privacyfence.web.mcp_dispatch import McpDispatcher
from privacyfence.web_approval_ui import WebApprovalUI

from ..helpers import policy_rules


def wait_until(predicate, timeout=2.0, interval=0.005) -> bool:
    """Poll ``predicate`` until it's true or ``timeout`` elapses.

    Used from a background thread to synchronize with state mutated by the
    event loop's thread, without an artificial fixed sleep -- ``time.sleep``
    releases the GIL, so the event-loop thread gets to make progress while
    this polls.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


async def wait_until_async(predicate, timeout=2.0, interval=0.005) -> bool:
    """``wait_until``'s counterpart for use directly in an async test body
    (the event-loop thread itself): the deferred-approval protocol resolves a
    pending approval via a scheduled asyncio task (approvals._drive_
    interaction), not a background OS thread, so the poll here must
    ``await asyncio.sleep`` -- a plain ``time.sleep`` loop would block the
    only thread that task can ever run on, and the predicate would never
    become true."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return predicate()


class FakeEvaluator:
    """Test double for ``gate._evaluate_auto_accept``. gate.py consults no
    evaluator object, so this class stands in *as*
    ``gate._evaluate_auto_accept`` itself, monkeypatched in directly:

        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))

    ``result`` is the same ``(bool, rule_name)`` shape v1's own
    ``should_auto_accept`` returned; ``__call__`` adapts it to
    ``_evaluate_auto_accept``'s real ``(operation_key, ctx) -> (bool, rule,
    rule_id)`` signature, reporting the same string for both `rule` and
    `rule_id` when it matches -- exactly what a real v2-store match does
    (see ``_evaluate_auto_accept``'s own docstring), so tests asserting on
    ``auto_accept_rule``/``rule_id`` together don't need two separate canned
    values for the ordinary case.
    """

    def __init__(self, result=(False, ""), source=None):
        self.result = result
        self.source = source
        self.calls = []

    def __call__(self, operation_key, ctx):
        self.calls.append((operation_key, ctx))
        ok, rule = self.result
        # The temp-accept window is no rule list; every other canned match reads as the person's.
        source = self.source if self.source is not None else ("" if rule == "session_temp_accept" else "person")
        return (ok, rule, rule if ok else "", source if ok else "")


def install_rules(table: dict) -> None:
    """Install ``policy_rules(table)`` as the current principal's hot-reloaded rule set -- what
    ``gate._evaluate_auto_accept`` reads via ``auto_accept.get_policy_v2_store_rules()``."""
    auto_accept.set_policy_v2_store_rules(policy_rules(table))


def _scope(predicate: str, *, connector: str | None = None, verb=None):
    """The real ``policy.propose.ProposableScope`` for ``predicate`` -- reused (not re-declared)
    so a canned "Always allow" test choice renders through the real ``policy.describe`` functions
    exactly like a genuine ``proposals_for()`` candidate would."""
    for entry in policy_propose.PROPOSABLE_SCOPES:
        if entry.predicate != predicate:
            continue
        if connector is not None and entry.connector != connector:
            continue
        if verb is not None and verb not in entry.verbs:
            continue
        return entry
    raise KeyError((predicate, connector, verb))


def make_proposal(predicate: str, value, tool: str, *, connector: str | None = None, widenings=()):
    """Build a real ``policy.propose.RuleProposal`` for a canned "Always allow" test choice, the
    same shape ``gate.py``'s own ``policy_propose.proposals_for()`` would offer for ``tool`` --
    ``verb``/``operation`` come from ``tool``'s own real registry entry (so the resulting
    ``PolicyRule`` always carries ``tool``'s real operation key, exactly like a genuine
    candidate would), while ``predicate``/``value`` are the ones this test wants to pretend
    matched."""
    entry = TOOL_REGISTRY[tool]
    scope = _scope(predicate, connector=connector, verb=entry.verb)
    return policy_propose.RuleProposal(
        scope=scope, value=value, verb=entry.verb, operation=entry.operation, widenings=widenings,
    )


def capture_added_rules(monkeypatch) -> list:
    """Patch ``gate.add_policy_v2_rules`` to record every call's rule list instead of writing to
    disk -- the "Always allow" flow's real persistence path."""
    added: list = []
    monkeypatch.setattr(gate, "add_policy_v2_rules", lambda rules: added.append(list(rules)) or True)
    return added


def assert_single_rule(added: list, predicate: str, value, operation: str) -> None:
    assert len(added) == 1
    [rules] = added
    [rule] = rules
    assert rule.predicate == predicate
    assert rule.value == value
    assert rule.operations == frozenset({operation})


def capture_temp_accepts(monkeypatch) -> list:
    """Patch ``gate.register_temp_accept`` (a bare module-level function, not an
    evaluator method) to record every call instead of arming the real grace window."""
    registered: list = []
    monkeypatch.setattr(gate, "register_temp_accept", lambda op, key: registered.append((op, key)))
    return registered


@pytest.fixture
def audit_dir(tmp_path):
    init_audit_logger(str(tmp_path))
    return tmp_path


def read_audit_entries(audit_dir):
    from privacyfence.audit_log import current_week
    week_file = audit_dir / f"{current_week()}.jsonl"
    if not week_file.exists():
        return []
    return [json.loads(line) for line in week_file.read_text(encoding="utf-8").splitlines()]


RAW = object()      # sentinel: never returned
FILTERED = object()  # sentinel: always what gated_call must return on success


async def gated_call_or_pending(**kwargs):
    """gate.gated_call(), with the pending result it raises (ADR 0093)
    returned instead -- exactly what web/mcp_dispatch.py hands the agent --
    for the deferred-protocol tests below, which follow one call through
    pending and then decided."""
    try:
        return await gate.gated_call(**kwargs)
    except ApprovalPending as pending:
        return pending.result


def base_kwargs(**overrides):
    kwargs = dict(
        connector="gmail",
        tool="gmail_get_message",
        tool_name="Read Gmail message",
        summary="from alice@example.com",
        sender="alice@example.com",
        raw_data=RAW,
        filtered_data=FILTERED,
        gate="review",
        preview={"from": "alice@example.com"},
        details_text="full body here",
        my_email="me@example.com",
    )
    kwargs.update(overrides)
    return kwargs


class TestAutoAcceptPath:
    async def test_auto_accepted_returns_filtered_data_without_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        called = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (called.append(a) or "deny", None))

        result = await gate.gated_call(**base_kwargs())

        assert result is FILTERED
        assert called == []  # popup never shown

        entries = read_audit_entries(audit_dir)
        assert len(entries) == 1
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["auto_accept_rule"] == "i_am_sender"

    async def test_auto_accept_evaluated_against_raw_not_filtered_data(self, monkeypatch, audit_dir):
        evaluator = FakeEvaluator((True, "some_rule"))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", evaluator)

        await gate.gated_call(**base_kwargs())

        assert len(evaluator.calls) == 1
        _, ctx = evaluator.calls[0]
        assert ctx.raw_data is RAW

    async def test_operation_key_uses_tool_to_operation_mapping(self, monkeypatch, audit_dir):
        evaluator = FakeEvaluator((True, "x"))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", evaluator)

        await gate.gated_call(**base_kwargs(connector="gmail", tool="gmail_get_message"))

        op_key, _ = evaluator.calls[0]
        assert op_key == "gmail.read_message"

    async def test_operation_key_falls_back_to_connector_dot_tool(self, monkeypatch, audit_dir):
        # Deliberately not a key in TOOL_TO_OPERATION, so this only exercises
        # the f"{connector}.{tool}" fallback formula, independent of however
        # many tools that mapping table grows to cover over time.
        evaluator = FakeEvaluator((True, "x"))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", evaluator)

        await gate.gated_call(**base_kwargs(connector="widget", tool="widget_do_thing"))

        op_key, _ = evaluator.calls[0]
        assert op_key == "widget.widget_do_thing"


class TestPolicyV2StoreRules:
    """gate._evaluate_auto_accept reads the on-disk v2 auto_accept: section
    (auto_accept.get_policy_v2_store_rules(), refreshed by the Settings page's add-rule action and
    at daemon startup) unconditionally -- there is no v1 evaluator (ADR 0004), no policy.engine
    switch to gate this behind and no second evaluator to compare against (see auto_accept.py's
    own module docstring)."""

    def _install(self, monkeypatch, rules):
        monkeypatch.setattr(gate, "get_policy_v2_store_rules", lambda: rules)

    async def test_matching_v2_store_rule_auto_accepts(self, monkeypatch, audit_dir):
        # gmail.anything is unconditional (like always_allow), so it needs no matching args --
        # what's under test here is that the v2-store layer is consulted at all, not any one
        # predicate's own matching logic (that's scopes.py's own test suite's job).
        self._install(monkeypatch, [PolicyRule(
            id="r-gmail-configure", predicate="gmail.anything", value=None,
            operations=frozenset({"gmail.read_message"}),
        )])

        result = await gate.gated_call(**base_kwargs())

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["auto_accept_rule"] == "r-gmail-configure"
        # A v2-store rule's own `.id` IS the canonical rule_id, trusted directly rather than
        # recomputed -- see gate._evaluate_auto_accept's own comment on this branch.
        assert entries[0]["rule_id"] == "r-gmail-configure"

    async def test_non_matching_v2_store_rule_falls_through_to_the_popup(self, monkeypatch, audit_dir):
        self._install(monkeypatch, [PolicyRule(
            id="r-other-op", predicate="always_allow", value=None,
            operations=frozenset({"drive.read_file_contents"}),  # not this call's own operation key
        )])
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert popup_calls == [1]  # fell through to the popup -- the v2-store rule never matched

    async def test_evaluation_error_is_swallowed_not_propagated(self, caplog, monkeypatch, audit_dir):
        # A raise from policy_engine.find_matching_rule itself (an unusual selector bug, say) must
        # fail closed to "no match", not crash the call -- see _evaluate_auto_accept's own
        # try/except around that call.
        def _raise(rules, operation_key, ctx):
            raise RuntimeError("boom")

        monkeypatch.setattr(gate.policy_engine, "find_matching_rule", _raise)
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))

        with caplog.at_level("WARNING", logger="privacyfence.gate"):
            result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED  # fell through to the popup -- the raise never reached gated_call
        assert popup_calls == [1]
        assert any("Policy evaluation raised" in r.message for r in caplog.records)


class TestRuleIdAttribution:
    """Rule attribution: AuditEntry.rule_id -- a decision in the audit log attributes to exactly
    one on-disk rule row, never an ambiguous rule name (a rule is identified by its id, since names
    can repeat; ADR 0074). There is only one rule source, so every real v2-store match always carries a
    rule_id. These tests exercise its two shapes -- a genuine
    store-rule match (rule_id == auto_accept_rule == the matched rule's own canonical id) and the
    temp-accept pseudo-match (no rule row at all) -- plus the two in-branch race-recheck call
    sites that also have to thread rule_id through correctly.
    """

    async def test_matched_v2_store_rule_gets_its_own_canonical_id(self, monkeypatch, audit_dir):
        install_rules({"gmail.read_message": [{"predicate": "always_allow"}]})

        result = await gate.gated_call(**base_kwargs())

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        expected_id = policy_store.rule_id_for("always_allow", None, ())
        assert entries[0]["auto_accept_rule"] == expected_id
        assert entries[0]["rule_id"] == expected_id

    async def test_temp_accept_grace_window_gets_no_rule_id(self, monkeypatch, audit_dir):
        # session_temp_accept is a session-scoped pseudo-match, never a stored rule row.
        install_rules({})
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))

        sheets_args = {"spreadsheet_id": "sheet-1", "range_a1": "A1:B2", "values": [["x"]]}
        await gate.gated_call(
            **base_kwargs(gate="popup", connector="drive", tool="drive_sheets_write_range", args=sheets_args),
        )
        await gate.gated_call(
            **base_kwargs(gate="popup", connector="drive", tool="drive_sheets_write_range", args=sheets_args),
        )

        entries = read_audit_entries(audit_dir)
        auto_accepted = [e for e in entries if e["decision"] == "auto_accepted"]
        assert len(auto_accepted) == 1
        assert auto_accepted[0]["auto_accept_rule"] == "session_temp_accept"
        assert auto_accepted[0]["rule_id"] == ""

    async def test_review_gates_own_race_recheck_also_carries_a_rule_id(self, monkeypatch, audit_dir):
        # gated_call's review branch re-checks _evaluate_auto_accept a second time, right before
        # showing the popup, for a rule created by another concurrently-resolved approval in the
        # meantime (see that call site's own comment) -- exercised here by having the outer,
        # top-level check see an empty store and the in-branch recheck see the real (installed)
        # one, so this exercises that second call site's own rule_id threading specifically, not
        # just the first (outer) one every other test here reaches.
        install_rules({"gmail.read_message": [{"predicate": "always_allow"}]})
        real_rules = auto_accept.get_policy_v2_store_rules()
        calls = []

        def flaky_rules():
            calls.append(1)
            return [] if len(calls) == 1 else real_rules

        monkeypatch.setattr(gate, "get_policy_v2_store_rules", flaky_rules)
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "deny", None))

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert popup_calls == []  # the second, in-branch check caught it before the popup ran
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["rule_id"] == policy_store.rule_id_for("always_allow", None, ())

    async def test_write_gates_own_race_recheck_also_carries_a_rule_id(self, monkeypatch, audit_dir):
        # The popup/write branch's own version of the review branch's re-check above.
        install_rules({"sheets.write_range": [{"predicate": "always_allow"}]})
        real_rules = auto_accept.get_policy_v2_store_rules()
        calls = []

        def flaky_rules():
            calls.append(1)
            return [] if len(calls) == 1 else real_rules

        monkeypatch.setattr(gate, "get_policy_v2_store_rules", flaky_rules)
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (popup_calls.append(1) or "deny", None))

        result = await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range",
            args={"spreadsheet_id": "sheet-1", "range_a1": "A1:B2", "values": [["x"]]},
        ))

        assert result is FILTERED
        assert popup_calls == []  # the second, in-branch check caught it before the popup ran
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["rule_id"] == policy_store.rule_id_for("always_allow", None, ())


    async def test_a_card_resolved_by_a_rule_change_audits_the_rule_id_and_source(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        install_rules({})
        kwargs = base_kwargs(gate="review")

        first = await gated_call_or_pending(**kwargs)
        assert first["status"] == "approval_pending"
        install_rules({"gmail.read_message": [{"predicate": "always_allow"}]})
        auto_accept.notify_rules_changed()

        assert await gated_call_or_pending(**kwargs) is FILTERED
        entries = read_audit_entries(audit_dir)
        expected_id = policy_store.rule_id_for("always_allow", None, ())
        assert entries[-1]["decision"] == "auto_accepted"
        assert (entries[-1]["rule_id"], entries[-1]["allowed_by"]) == (expected_id, "person_rule")

class TestReviewGateDecisions:
    async def test_deny_raises_and_audits_rejected(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("deny", None))

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"

    async def test_plain_accept_returns_filtered_and_audits_approved(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"
        assert entries[0]["auto_accept_rule"] == ""

    async def test_no_matching_grant_or_rule_falls_through_to_popup_with_evaluator_consulted(
        self, monkeypatch, audit_dir,
    ):
        # The mismatch counterpart to TestAutoAcceptPath's match case above.
        # Every other test in this class reaches the popup under the same
        # FakeEvaluator() default (False, "") -- proving that's correct
        # behavior, not just a fixture default nothing checks, needs its own
        # case: the evaluator must actually be consulted (not skipped) and
        # its "no match" must be the real reason the popup ran, not an
        # accident of gated_call's control flow.
        evaluator = FakeEvaluator((False, ""))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", evaluator)
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(
            gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None),
        )

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        # gated_call re-checks once more right before showing the popup (the
        # concurrent-approval coalescing race -- see TestCoalescing), so this
        # is >=1, not ==1; every call must still report the configured
        # mismatch, not get silently skipped.
        assert len(evaluator.calls) >= 1
        assert popup_calls == [1]  # ...and its "no match" is why the popup ran
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"
        assert entries[0]["auto_accept_rule"] == ""

    async def test_show_read_popup_receives_one_choice_when_suggestion_exists(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("i_am_sender", None, "gmail_get_message")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["accept_all_choices"] = accept_all_choices
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review"))

        assert captured["accept_all_choices"] == [("0", "if I'm sender")]

    async def test_show_read_popup_receives_no_choices_without_a_suggestion(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["accept_all_choices"] = accept_all_choices
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review"))

        assert captured["accept_all_choices"] == []

    async def test_show_read_popup_receives_two_choices_for_a_multi_candidate_item(
        self, monkeypatch, audit_dir,
    ):
        # The multi-button window: each matching candidate
        # becomes its own (index, short_label) entry, not a single
        # top-priority hint.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposals = [
            make_proposal("i_am_owner", None, "gmail_get_message"),
            make_proposal("approved_folder", ["f1"], "gmail_get_message"),
        ]
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: proposals)
        captured = {}

        def fake_show_read_popup(*args, **kwargs):
            captured["accept_all_choices"] = args[3]  # positional -- see gate.py's own call
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review"))

        assert captured["accept_all_choices"] == [
            ("0", "if I own it"), ("1", "this folder"),
        ]


class TestDeliveryAuditField:
    """gated_call's own ``delivery`` kwarg (default "") reaches the audit
    entry unchanged --
    the fact that drive_download_file/gmail_download_attachment/
    confluence_download_attachment carry a delivery path is itself worth
    auditing, distinct from the ordinary accept/deny decision."""

    async def test_defaults_to_empty_string_for_an_ordinary_call(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["delivery"] == ""

    async def test_carries_through_on_approval(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        await gate.gated_call(**base_kwargs(gate="review", delivery="inline_base64"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["delivery"] == "inline_base64"

    async def test_carries_through_on_auto_accept(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator(result=(True, "some_rule")))

        await gate.gated_call(**base_kwargs(gate="review", delivery="staged_link"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["delivery"] == "staged_link"

    async def test_carries_through_on_denial(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("deny", None))

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(gate="review", delivery="staged_link"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"
        assert entries[0]["delivery"] == "staged_link"


class TestAcceptAll:
    async def test_accept_all_confirmed_creates_rule_and_audits(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("trusted_sender_domain", ["example.com"], "gmail_get_message")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review", connector="gmail", tool="gmail_get_message"))

        assert result is FILTERED
        assert_single_rule(added, "trusted_sender_domain", ["example.com"], "gmail.read_message")

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_accept_all"
        assert entries[0]["auto_accept_rule"] == "trusted_sender_domain"

    async def test_accept_all_without_suggestion_falls_back_to_plain_approve(self, monkeypatch, audit_dir):
        # Shouldn't happen against the real window (no Always-allow button
        # renders with zero choices) -- but a defensive "no matching
        # candidate" chosen_index must still degrade to a plain accept.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", None))
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert added == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"

    async def test_accept_all_cancelled_confirmation_still_returns_data_once_but_no_rule(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("i_am_sender", None, "gmail_get_message")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: False)
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert added == []  # no standing rule created
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"  # accepted once, not via a rule


class TestAcceptAllMultipleChoices:
    """When proposals_for() returns 2+ candidates for the same item
    (e.g. a Drive file you own that's also in an approved folder), the
    popup renders one "Always allow" button per candidate --
    which rule gets created is decided by *which button was clicked*
    (chosen_index, the popup's own return value), not a second chooser
    dialog shown after a single generic Always-allow click."""

    def _two_choices(self, monkeypatch):
        proposals = [
            make_proposal("i_am_owner", None, "gmail_get_message"),
            make_proposal("approved_folder", ["f1"], "gmail_get_message"),
        ]
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: proposals)

    async def test_second_candidate_clicked_creates_that_specific_rule(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        self._two_choices(monkeypatch)
        # Index 1 -- the second button ("approved_folder"'s), not the first.
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 1))
        confirm_calls = []
        monkeypatch.setattr(
            gate, "show_rule_confirmation_popup",
            lambda description, *, sensitive=False: confirm_calls.append(description) or True,
        )
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert len(confirm_calls) == 1  # the same single-item confirm dialog every candidate gets
        assert_single_rule(added, "approved_folder", ["f1"], "gmail.read_message")
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_accept_all"
        assert entries[0]["auto_accept_rule"] == "approved_folder"

    async def test_first_candidate_clicked_creates_that_rule_instead(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        self._two_choices(monkeypatch)
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert_single_rule(added, "i_am_owner", None, "gmail.read_message")

    async def test_multiple_choices_cancelled_confirmation_still_accepts_once_but_no_rule(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        self._two_choices(monkeypatch)
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 1))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: False)  # cancelled
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert added == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"  # accepted once, not via a rule

    async def test_out_of_range_chosen_index_degrades_to_plain_accept(self, monkeypatch, audit_dir):
        # Defensive bounds-check against the popup's own JS bridge --
        # shouldn't happen against the real button row, but must not raise.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        self._two_choices(monkeypatch)
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 5))
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert added == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"

    async def test_single_matching_candidate_still_uses_the_same_confirm_popup(
        self, monkeypatch, audit_dir,
    ):
        # Regression guard: exactly one candidate behaves identically to the
        # multi-candidate case above, just with only index 0 to click.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("i_am_sender", None, "gmail_get_message")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert_single_rule(added, "i_am_sender", None, "gmail.read_message")


class TestAcceptAllWrites:
    """The write-gate counterpart to TestAcceptAll -- gate.py's popup branch drives its own
    "Always allow" button from the same policy_propose.proposals_for()/rules_for_proposal()
    machinery the review branch already uses, not a write-only suggestion table of its own."""

    async def test_accept_all_confirmed_creates_rule_and_audits(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("label_name_allowlist", ["Newsletters"], "gmail_add_label", connector="gmail")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="popup", connector="gmail", tool="gmail_add_label"))

        assert result is FILTERED
        assert_single_rule(added, "label_name_allowlist", ["Newsletters"], "gmail.add_label")
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_accept_all"
        assert entries[0]["auto_accept_rule"] == "label_name_allowlist"

    async def test_confirmation_uses_policy_describe_confirmation_text(self, monkeypatch, audit_dir):
        # policy/describe.py's rendering (rule -> sentence, tool coverage) replaced
        # auto_accept.py's old describe_rule()/describe_rule_change() hand-written tables -- this
        # exercises that gate.py's write-gate confirmation dialog goes through it, with the actual
        # chosen proposal, not some stale/ad-hoc text.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("approved_project_keys", ["PFQA"], "jira_create_issue")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept_all", 0))
        captured = {}

        def fake_confirm(description, *, sensitive=False):
            captured["description"] = description
            # Not marked sensitive, and that is the point: this dialog is a
            # second step inside a card whose own accept_all already took
            # both decide-time gates. Marking it would ask for a second
            # passkey tap on one decision -- see approvals.
            # PendingApprovalRegistry.register_confirm.
            captured["sensitive"] = sensitive
            return True

        monkeypatch.setattr(gate, "show_rule_confirmation_popup", fake_confirm)
        monkeypatch.setattr(gate, "add_policy_v2_rules", lambda rules: True)

        await gate.gated_call(**base_kwargs(gate="popup", connector="jira", tool="jira_create_issue"))

        assert captured["description"] == policy_describe.confirmation_text(proposal)
        assert captured["sensitive"] is False

    async def test_accept_all_without_suggestion_falls_back_to_plain_approve(self, monkeypatch, audit_dir):
        # gmail_send_message has no operation key at all -- even if the (real) popup somehow
        # returned "accept_all" (no Always-allow button ever renders with zero choices), there's
        # no proposal to act on, so this must behave like a plain accept.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept_all", None))
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="popup", connector="gmail", tool="gmail_send_message"))

        assert result is FILTERED
        assert added == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"

    async def test_accept_all_cancelled_confirmation_still_accepts_once_but_no_rule(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("label_name_allowlist", ["Newsletters"], "gmail_add_label", connector="gmail")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: False)
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(gate="popup", connector="gmail", tool="gmail_add_label"))

        assert result is FILTERED
        assert added == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"

    async def test_drive_write_offers_approved_sandbox_folder_end_to_end(self, monkeypatch, audit_dir):
        # End-to-end through the real (unmocked) proposals_for, for one
        # of the 13 Drive/Sheets/Docs write operations that now share the
        # sandbox-folder suggestion.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_write_file_content",
            raw_data={"file": SimpleNamespace(parent_ids=["folder1"]), "content_preview": "x"},
        ))

        assert result is FILTERED
        assert_single_rule(added, "approved_sandbox_folder", ["folder1"], "drive.write_file")
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_accept_all"
        assert entries[0]["auto_accept_rule"] == "approved_sandbox_folder"

    async def test_gmail_create_draft_offers_the_unconditional_always_allow_rule(self, monkeypatch, audit_dir):
        # End-to-end through the real (unmocked) proposals_for -- unlike
        # every other write suggestion, always_allow has no recipient/value
        # to scope it to, so this also exercises policy_describe's own
        # "no value" formatting for the confirmation popup.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept_all", 0))
        captured = {}
        monkeypatch.setattr(
            gate, "show_rule_confirmation_popup",
            lambda description, *, sensitive=False: captured.setdefault("description", description) or True,
        )
        added = capture_added_rules(monkeypatch)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", connector="gmail", tool="gmail_create_draft",
            args={"to": "anyone@example.com"},
        ))

        assert result is FILTERED
        assert_single_rule(added, "always_allow", None, "gmail.create_draft")
        expected_proposal = make_proposal("always_allow", None, "gmail_create_draft")
        assert captured["description"] == policy_describe.confirmation_text(expected_proposal)
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_accept_all"
        assert entries[0]["auto_accept_rule"] == "always_allow"

    async def test_show_popup_receives_one_choice_when_suggestion_exists(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("label_name_allowlist", ["Newsletters"], "gmail_add_label", connector="gmail")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["accept_all_choices"] = accept_all_choices
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(gate="popup", connector="gmail", tool="gmail_add_label"))

        assert captured["accept_all_choices"] == [("0", "this label")]

    async def test_show_popup_receives_no_choices_without_suggestion(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["accept_all_choices"] = accept_all_choices
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(gate="popup", connector="gmail", tool="gmail_create_draft"))

        assert captured["accept_all_choices"] == []

    async def test_show_popup_receives_the_short_rule_hint_for_the_suggestion(self, monkeypatch, audit_dir):
        # The write-gate counterpart to the review-gate's own equivalent
        # test above -- same policy_describe.button_label() derivation, off
        # a real proposals_for() candidate.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("label_name_allowlist", ["Newsletters"], "gmail_add_label", connector="gmail")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        captured = {}

        def fake_show_popup(*args, **kwargs):
            captured["accept_all_choices"] = args[8]  # positional -- see gate.py's own call
            captured.update(kwargs)
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(gate="popup", connector="gmail", tool="gmail_add_label"))

        assert captured["accept_all_choices"] == [("0", "this label")]

    async def test_show_popup_receives_an_empty_hint_for_the_unconditional_always_allow_rule(
        self, monkeypatch, audit_dir,
    ):
        # gmail_create_draft's real suggestion is always_allow -- the one
        # rule with no category to name, so the button stays plain "Always
        # allow" even though a choice is still offered for it.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("always_allow", None, "gmail_create_draft")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        captured = {}

        def fake_show_popup(*args, **kwargs):
            captured["accept_all_choices"] = args[8]  # positional -- see gate.py's own call
            captured.update(kwargs)
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(gate="popup", connector="gmail", tool="gmail_create_draft"))

        assert captured["accept_all_choices"] == [("0", "")]

    async def test_show_popup_receives_preview_tables_and_blocks_and_table_only(self, monkeypatch, audit_dir):
        # Regression: these three were threaded through show_read_popup
        # (the review-gate branch below) but never forwarded to show_popup
        # at all -- a write connector passing preview_tables/preview_blocks
        # (e.g. drive_sheets_write_range's own values table, jira_create_
        # issue's Description heading) had it silently dropped before ever
        # reaching the real approval window, even though gated_call()'s own
        # signature accepted the kwargs with no error.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["preview_tables"] = preview_tables
            captured["preview_blocks"] = preview_blocks
            captured["table_only"] = table_only
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)
        table = {"headers": ["A", "B"], "rows": [["1", "2"]]}
        blocks = [{"type": "heading", "label": "Description"}]

        await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range",
            preview_tables=[table], preview_blocks=blocks, table_only=True,
        ))

        assert captured["preview_tables"] == [table]
        assert captured["preview_blocks"] == blocks
        assert captured["table_only"] is True

    async def test_pii_gate_never_applies_to_a_write_accept_all(self, monkeypatch, audit_dir):
        # Sanity check on the module docstring's own claim: the popup branch
        # never touches pii_categories/show_pii_confirmation_popup at all,
        # accept_all included -- there's no "possible PII flowed in from an
        # external source" to confirm on a write.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("label_name_allowlist", ["Newsletters"], "gmail_add_label", connector="gmail")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)
        monkeypatch.setattr(gate, "add_policy_v2_rules", lambda rules: True)

        def boom(*a, **k):
            raise AssertionError("show_pii_confirmation_popup must never be called for a write")

        monkeypatch.setattr(gate, "show_pii_confirmation_popup", boom)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", connector="gmail", tool="gmail_add_label",
            details_text="His SSN is 123-45-6789 on file.",
        ))
        assert result is FILTERED


class TestPreflightAutoAccept:
    """gate.preflight_auto_accept() -- backs privacyfence_check_policy's matched_rule_id,
    reading the v2 store directly (no evaluator argument, no second rule source to disagree
    with -- see this module's TestPolicyV2StoreRules/TestRuleIdAttribution for the
    equivalent gated_call()-level coverage)."""

    def setup_method(self):
        auto_accept.set_policy_v2_store_rules([])

    def teardown_method(self):
        auto_accept.set_policy_v2_store_rules([])

    def test_no_configured_rule_is_requires_review_with_no_ids(self):
        verdict, matched_rule, matched_rule_id, _reason, _source = gate.preflight_auto_accept(
            "gmail.read_message", {},
        )
        assert (verdict, matched_rule, matched_rule_id) == ("requires_review", "", "")

    def test_v1_args_only_match_reports_the_same_id_for_both_fields(self):
        install_rules({"gmail.create_draft": [{"predicate": "to_is_myself"}]})
        verdict, matched_rule, matched_rule_id, _reason, _source = gate.preflight_auto_accept(
            "gmail.create_draft", {"to": "me@example.com"}, "me@example.com",
        )
        assert verdict == "auto_accept"
        # matched_rule/matched_rule_id are always the same value -- the matched rule's own
        # canonical, content-derived id (policy.store.rule_id_for), never a bare predicate name.
        expected_id = policy_store.rule_id_for("to_is_myself", None, ())
        assert matched_rule == expected_id
        assert matched_rule_id == expected_id

    def test_data_dependent_v1_rule_is_unknown_with_no_ids(self):
        # approved_folder needs the fetched file's parent_ids -- data-dependent, so preflight can
        # never resolve it from args alone.
        install_rules({"drive.read_file_contents": [{"predicate": "approved_folder", "value": ["f1"]}]})
        verdict, matched_rule, matched_rule_id, _reason, _source = gate.preflight_auto_accept(
            "drive.read_file_contents", {},
        )
        assert (verdict, matched_rule, matched_rule_id) == ("unknown", "", "")

    def test_store_only_rule_with_no_v1_counterpart_still_predicts_auto_accept(self):
        # apps_script.project has no v1 rule shape at all -- there was never a v1 evaluator
        # that could predict this operation key at all. The always-on v2-store layer is what
        # makes it predictable.
        auto_accept.set_policy_v2_store_rules([
            PolicyRule(
                id="r-apps-script", predicate="apps_script.project", value=["script1"],
                operations=frozenset({"apps_script.read_content"}),
            ),
        ])
        verdict, matched_rule, matched_rule_id, _reason, _source = gate.preflight_auto_accept(
            "apps_script.read_content", {"script_id": "script1"},
        )
        assert verdict == "auto_accept"
        assert matched_rule == "r-apps-script"
        assert matched_rule_id == "r-apps-script"

    def test_stored_grist_document_rule_auto_accepts_only_that_document(self):
        auto_accept.set_policy_v2_store_rules([
            PolicyRule(
                id="r-grist", predicate="grist.document", value=["DOC1"],
                operations=frozenset({"grist.read_records"}),
            ),
        ])
        verdict, matched_rule, _id, _reason, _source = gate.preflight_auto_accept(
            "grist.read_records", {"doc_id": "DOC1", "table_id": "T"},
        )
        assert (verdict, matched_rule) == ("auto_accept", "r-grist")
        verdict, _rule, _id, _reason, _source = gate.preflight_auto_accept(
            "grist.read_records", {"doc_id": "DOC2", "table_id": "T"},
        )
        assert verdict != "auto_accept"

    def test_stored_miro_board_rule_auto_accepts_only_that_board(self):
        auto_accept.set_policy_v2_store_rules([
            PolicyRule(
                id="r-miro", predicate="miro.board", value=["uXjVOD6LSME="],
                operations=frozenset({"miro.list_items"}),
            ),
        ])
        verdict, matched_rule, _id, _reason, _source = gate.preflight_auto_accept(
            "miro.list_items", {"board_id": "uXjVOD6LSME="},
        )
        assert (verdict, matched_rule) == ("auto_accept", "r-miro")
        verdict, _rule, _id, _reason, _source = gate.preflight_auto_accept(
            "miro.list_items", {"board_id": "o9J_kzZb3Xg="},
        )
        assert verdict != "auto_accept"

    def test_stored_peek_page_rule_covers_a_new_version_only(self):
        auto_accept.set_policy_v2_store_rules([
            PolicyRule(
                id="r-peek", predicate="peek.page", value=["dash"],
                operations=frozenset({"peek.upload_page"}),
            ),
        ])
        verdict, matched_rule, _id, _reason, _source = gate.preflight_auto_accept("peek.upload_page", {"slug": "dash"})
        assert (verdict, matched_rule) == ("auto_accept", "r-peek")
        verdict, _rule, _id, _reason, _source = gate.preflight_auto_accept("peek.upload_page", {"slug": ""})
        assert verdict != "auto_accept"

    @pytest.mark.parametrize("verb, operation", [
        (Verb.READ, "grist.read_records"),  # also what grist_export_records and grist_export_sql resolve to
        (Verb.ADD, "grist.import_csv"),
        (Verb.UPDATE, "grist.update_csv"),
    ])
    def test_grist_document_rule_auto_accepts_the_csv_and_export_operations(self, verb, operation):
        auto_accept.set_policy_v2_store_rules(
            policy_catalogue.rules_for_catalogue_entry("grist.document", ["DOC1"], [verb])
        )
        verdict, _rule, _id, _reason, _source = gate.preflight_auto_accept(operation, {"doc_id": "DOC1", "table_id": "T"})
        assert verdict == "auto_accept"
        verdict, _rule, _id, _reason, _source = gate.preflight_auto_accept(operation, {"doc_id": "DOC2", "table_id": "T"})
        assert verdict != "auto_accept"

    @pytest.mark.parametrize("tool, operation", [
        ("grist_export_records", "grist.read_records"),
        ("grist_export_sql", "grist.read_records"),
        ("grist_import_csv", "grist.import_csv"),
        ("grist_update_csv", "grist.update_csv"),
    ])
    def test_grist_csv_and_export_tools_resolve_to_a_ruled_operation(self, tool, operation):
        assert auto_accept.TOOL_TO_OPERATION[tool] == operation

    def test_store_layer_upgrades_requires_review_to_unknown_when_data_dependent(self):
        auto_accept.set_policy_v2_store_rules([
            PolicyRule(
                id="r-folder", predicate="approved_folder", value=["f1"],
                operations=frozenset({"apps_script.read_content"}),
            ),
        ])
        verdict, _matched_rule, matched_rule_id, _reason, _source = gate.preflight_auto_accept(
            "apps_script.read_content", {},
        )
        assert verdict == "unknown"
        assert matched_rule_id == ""

    def test_rule_that_cannot_cover_the_tool_is_not_cited(self):
        # A read-only "conversations I'm a member of" rule shares slack.read_messages with
        # slack_search_messages but can never accept the search, so it must not make the search's
        # verdict "unknown" (the gate denies it at run time).
        auto_accept.set_policy_v2_store_rules([
            PolicyRule(
                id="r-mine-read", predicate="slack.my_conversations", value=None,
                operations=frozenset({"slack.read_messages"}),
            ),
        ])
        verdict, _rule, _id, reason, _source = gate.preflight_auto_accept(
            "slack.read_messages", {"member_only": True}, tool="slack_search_messages",
        )
        assert verdict == "requires_review"
        assert "r-mine-read" not in reason
        verdict, _rule, _id, reason, _source = gate.preflight_auto_accept(
            "slack.read_messages", {"channel_id": "C1"}, tool="slack_get_channel_history",
        )
        assert verdict == "unknown"
        assert "r-mine-read" in reason

    def test_search_rule_on_the_shared_key_is_still_cited_for_the_search(self):
        auto_accept.set_policy_v2_store_rules([
            PolicyRule(
                id="r-mine-search", predicate="slack.my_conversations_all_results", value=None,
                operations=frozenset({"slack.read_messages"}),
            ),
        ])
        verdict, _rule, _id, reason, _source = gate.preflight_auto_accept(
            "slack.read_messages", {"member_only": True}, tool="slack_search_messages",
        )
        assert verdict == "unknown"
        assert "r-mine-search" in reason


class TestProposePolicyChange:
    """gate.propose_policy_change() -- the MCP bridge writer for the auto_accept: section."""

    @pytest.fixture(autouse=True)
    def _setup(self, tmp_path, monkeypatch):
        self._config_path = tmp_path / "settings.yaml"
        self._config_path.write_text("auto_accept: {}\n", encoding="utf-8")
        auto_accept.init_config_path(str(self._config_path))
        auto_accept.set_policy_v2_store_rules([])
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)
        # Where the scoped-token file a test seeds lives; a rule change must never touch it (ADR 0236).
        monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)

    def teardown_method(self):
        auto_accept.set_policy_v2_store_rules([])

    @staticmethod
    def _seed_token(row_ids):
        """A token holding its own row for each of ``row_ids``."""
        token = ScopedToken(
            id="st-0123456789ab", label="sales-sync", digest="d", principal_id="local", principal_email="",
            principal_display_name="", created_at=0.0, expires_at=1e12, tools=frozenset({"gmail_get_message"}),
            rules=_token_rows([_gmail_read_rule(row_id) for row_id in row_ids]),
        )
        path = paths.authority_dir(current_principal()) / scoped_tokens.STORE_FILE_NAME
        secure_files.atomic_write_json(path, {"version": 2, "tokens": [scoped_tokens._to_json(token)]})
        store = scoped_tokens.ScopedTokenStore(lambda: [current_principal()])
        store.load()
        scoped_tokens.set_store(store)
        return token

    @staticmethod
    def _carried(token):
        reread = scoped_tokens.get_store().get(token.principal_id, token.id)
        assert reread is not None
        assert reread.rules == token.rules
        return {row.id for row in reread.rules}

    async def test_confirmed_add_persists_to_the_auto_accept_section(self, audit_dir):
        result = await gate.propose_policy_change(
            operation="add", reason="Trusting the sandbox folder.",
            group="drive.folder", value=["folder1"], verbs=["read", "download"],
        )
        assert result["confirmed"] is True
        assert result["changed"] is True
        cfg = yaml.safe_load(self._config_path.read_text(encoding="utf-8"))
        assert cfg["auto_accept"]["version"] == 3
        assert cfg["auto_accept"]["rules"][0]["scope"] == "drive.folder"
        assert "migrated_to_policy_v2" not in cfg
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "policy_rule_changed_via_bridge_proposal"

    async def test_a_title_instead_of_an_id_is_refused_before_any_popup(self, audit_dir, monkeypatch):
        shown = []
        monkeypatch.setattr(
            gate, "show_rule_confirmation_popup", lambda *a, **k: (shown.append(a) or True),
        )
        with pytest.raises(ValueError, match="not a Slack ID"):
            await gate.propose_policy_change(
                operation="add", reason="x", group="slack.channel", value="general", verbs=["read"],
            )
        assert shown == []
        cfg = yaml.safe_load(self._config_path.read_text(encoding="utf-8"))
        assert cfg["auto_accept"] == {}

    async def test_the_bridge_add_returns_the_row_id(self, audit_dir):
        result = await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        again = await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["download"],
        )

        row_id = scope_rows.row_id_for("drive.folder", ["folder1"])
        assert result["rule_ids"] == [row_id]
        assert again["rule_ids"] == [row_id]
        assert [row.id for row in auto_accept.get_policy_rows()] == [row_id]
        assert read_audit_entries(audit_dir)[0]["auto_accept_rule"] == row_id

    async def test_the_popups_always_allow_lands_in_an_existing_row(self):
        await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        proposal = make_proposal("approved_folder", ["folder1"], "drive_download_file", connector="drive")

        # What the popup's "Always allow" writes (gate.py's accept_all handling).
        assert gate.add_policy_v2_rules(policy_propose.rules_for_proposal(proposal)) is True

        (row,) = auto_accept.get_policy_rows()
        assert row.id == scope_rows.row_id_for("drive.folder", ["folder1"])
        assert {Verb.READ, Verb.DOWNLOAD} <= row.verbs

    async def test_the_dialog_it_raises_is_marked_sensitive(self, monkeypatch):
        """Nothing gated this dialog before it appeared -- an MCP client asked, no card was shown -- so
        confirming it is the whole of the gate on a rule that decides what
        auto-accepts in future. web/routes_approvals.py's decide route reads
        that flag off the ``PendingApproval`` and holds the confirm to the
        same two checks web/routes_settings.py holds a
        ``_SENSITIVE_ACTIONS`` name to; without it the dialog inherits
        ``webauthn_stepup.is_step_up_required``'s "a confirm is a second
        step inside a decision the caller's own card already gated", which
        is exactly what this call site is not."""
        seen = {}

        def confirm(description, *, sensitive=False):
            seen["sensitive"] = sensitive
            return True

        monkeypatch.setattr(gate, "show_rule_confirmation_popup", confirm)
        await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        assert seen["sensitive"] is True

    async def test_confirmed_add_is_visible_to_get_policy_v2_rules(self, audit_dir):
        await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        rules = auto_accept.get_policy_v2_rules()
        assert any(r.predicate == "approved_folder" and r.value == ["folder1"] for r in rules)

    async def test_add_with_an_ungoverned_verb_raises_before_any_popup(self):
        popup_calls = []
        with pytest.raises(ValueError, match="cannot govern"):
            await gate.propose_policy_change(
                operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["send"],
            )
        assert popup_calls == []

    async def test_add_with_no_real_verbs_raises(self):
        with pytest.raises(ValueError, match="verbs must include"):
            await gate.propose_policy_change(
                operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["not_a_verb"],
            )

    async def test_remove_of_an_unknown_rule_id_raises(self):
        with pytest.raises(ValueError, match="Unknown rule id"):
            await gate.propose_policy_change(operation="remove", reason="x", rule_id="r-does-not-exist")

    async def test_confirmed_remove_deletes_the_rule_and_audits(self, audit_dir):
        add_result = await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        rule_id = add_result["rule_ids"][0]

        result = await gate.propose_policy_change(operation="remove", reason="Cleaning up.", rule_id=rule_id)

        assert result["confirmed"] is True
        assert result["changed"] is True
        assert auto_accept.get_policy_v2_rules() == []
        entries = read_audit_entries(audit_dir)
        assert entries[-1]["decision"] == "policy_rule_removed_via_bridge_proposal"

    async def test_update_removes_the_old_rule_and_adds_the_new_one(self, audit_dir):
        add_result = await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        old_id = add_result["rule_ids"][0]

        update_result = await gate.propose_policy_change(
            operation="update", reason="Narrowing to a different folder.", rule_id=old_id,
            group="drive.folder", value=["folder2"], verbs=["read"],
        )

        assert update_result["confirmed"] is True
        rules = auto_accept.get_policy_v2_rules()
        assert [r.value for r in rules] == [["folder2"]]

    async def test_update_leaves_scoped_tokens_alone(self, audit_dir):
        add_result = await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        old_id = add_result["rule_ids"][0]
        token = self._seed_token([old_id, "r-other"])

        await gate.propose_policy_change(
            operation="update", reason="Narrowing to a different folder.", rule_id=old_id,
            group="drive.folder", value=["folder2"], verbs=["read"],
        )

        assert self._carried(token) == {old_id, "r-other"}

    async def test_remove_leaves_scoped_tokens_alone(self, audit_dir):
        add_result = await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        rule_id = add_result["rule_ids"][0]
        token = self._seed_token([rule_id, "r-other"])

        await gate.propose_policy_change(operation="remove", reason="Cleaning up.", rule_id=rule_id)

        assert self._carried(token) == {rule_id, "r-other"}

    async def test_update_with_an_unknown_rule_id_raises_before_any_popup(self, monkeypatch):
        popup_calls = []
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: popup_calls.append(1) or True)
        with pytest.raises(ValueError, match="Unknown rule id"):
            await gate.propose_policy_change(
                operation="update", reason="x", rule_id="r-does-not-exist",
                group="drive.folder", value=["folder1"], verbs=["read"],
            )
        assert popup_calls == []

    async def test_declined_confirmation_raises_and_persists_nothing(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: False)
        with pytest.raises(gate.GateDeniedError) as excinfo:
            await gate.propose_policy_change(
                operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
            )
        # The confirm's Cancel carries no feedback, but gets the clearer default (ADR 0083).
        assert str(excinfo.value) == (
            "Request denied by user. Don't retry the same call; ask the user how to proceed."
        )
        assert auto_accept.get_policy_v2_rules() == []

    async def test_unattended_connection_denies_without_showing_a_popup(self, monkeypatch, audit_dir):
        popup_calls = []
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: popup_calls.append(1) or True)
        with gate.unattended_scope(True):
            with pytest.raises(RuntimeError, match="unattended session"):
                await gate.propose_policy_change(
                    operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
                )
        assert popup_calls == []
        assert auto_accept.get_policy_v2_rules() == []

    async def test_unknown_operation_raises(self):
        with pytest.raises(ValueError, match="Unknown operation"):
            await gate.propose_policy_change(operation="destroy", reason="x")

    async def test_re_adding_the_same_rule_audits_as_no_op(self, audit_dir):
        await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        result = await gate.propose_policy_change(
            operation="add", reason="x", group="drive.folder", value=["folder1"], verbs=["read"],
        )
        assert result["changed"] is False


class TestPopupGateWrites:
    async def test_accept_returns_filtered_and_audits_approved(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        read_popup_called = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (read_popup_called.append(1) or "deny", None))
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))

        result = await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        assert result is FILTERED
        assert read_popup_called == []  # write gate never shows the read popup
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"

    async def test_deny_raises_and_audits_rejected(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("deny", None))

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"

    async def test_matching_rule_auto_accepts_without_a_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "trusted_sender_domain")))
        popup_calls = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (popup_calls.append(1) or "deny", None))

        result = await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        assert result is FILTERED
        assert popup_calls == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"

    async def test_no_matching_rule_falls_through_to_popup_with_evaluator_consulted(
        self, monkeypatch, audit_dir,
    ):
        # The mismatch counterpart to test_matching_rule_auto_accepts_
        # without_a_popup above -- proves the popup is reached because the
        # evaluator was genuinely consulted and found no match, the same
        # property TestReviewGateDecisions asserts for the read side.
        evaluator = FakeEvaluator((False, ""))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", evaluator)
        popup_calls = []
        monkeypatch.setattr(
            gate, "show_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None),
        )

        result = await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        assert result is FILTERED
        # Same coalescing re-check as the review branch's counterpart above.
        assert len(evaluator.calls) >= 1
        assert popup_calls == [1]
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"
        assert entries[0]["auto_accept_rule"] == ""

    async def test_write_gate_never_triggers_the_pii_confirmation_gate(self, monkeypatch, audit_dir):
        # Unlike the review (read) gate -- see TestPIIGate -- writes are
        # content Claude itself generated, not personal data flowing in from
        # an external source, so this gate's confirmation-dialog machinery
        # (pii_categories / show_pii_confirmation_popup / the audit log's
        # pii_detected field) never engages for a write. It's still scanned
        # for the separate, informational write_content_flags signal -- see
        # TestWriteContentFlags below -- which doesn't touch any of these.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["details"] = details
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)
        confirm_calls = []
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda *a, **k: confirm_calls.append(1) or True)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", tool="gmail_create_draft",
            details_text="Please wire the deposit to DE89370400440532013000.",
        ))

        assert result is FILTERED
        assert confirm_calls == []
        assert "DE89370400440532013000" in captured["details"]
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"
        assert entries[0]["pii_detected"] is False


class TestUploadPiiGate:
    """upload_pii_scan_text is the one deliberate exception to
    TestPopupGateWrites's "the write gate never triggers the PII
    confirmation gate" -- only ever set by drive_upload_file, since its
    payload can be external content Claude never read. When set, this
    behaves like the review-gate's own pii_categories: forces
    show_pii_confirmation_popup, overrides a matching auto-accept rule, and
    folds into the audit log's pii_detected field -- unlike
    write_content_flags, which stays informational-only regardless.
    """

    PII_TEXT = "Please wire the deposit to DE89370400440532013000, thanks."

    async def test_no_upload_pii_scan_text_never_shows_confirmation_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))
        confirm_calls = []
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda *a, **k: confirm_calls.append(1) or True)

        result = await gate.gated_call(**base_kwargs(gate="popup", tool="drive_upload_file"))

        assert result is FILTERED
        assert confirm_calls == []

    async def test_clean_upload_pii_scan_text_never_shows_confirmation_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))
        confirm_calls = []
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda *a, **k: confirm_calls.append(1) or True)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file", upload_pii_scan_text="nothing sensitive here",
        ))

        assert result is FILTERED
        assert confirm_calls == []

    async def test_flagged_upload_pii_scan_text_forces_confirmation(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file", upload_pii_scan_text=self.PII_TEXT,
        ))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"
        assert entries[0]["pii_detected"] is True

    async def test_declining_confirmation_denies_the_whole_upload(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: False)

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(
                gate="popup", tool="drive_upload_file", upload_pii_scan_text=self.PII_TEXT,
            ))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"
        assert entries[0]["pii_detected"] is True

    async def test_flagged_upload_pii_scan_text_sets_upload_forced_true_on_the_popup(
        self, monkeypatch, audit_dir,
    ):
        # v2's "write-forced" PII card (see approval_window_html.py's
        # _risk_section_html) needs to know this popup is about to force the
        # same second confirmation the read side gets -- show_popup's
        # upload_forced kwarg is how gate.py signals that.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(*args, **kwargs):
            captured.update(kwargs)
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file", upload_pii_scan_text=self.PII_TEXT,
        ))

        assert captured["upload_forced"] is True

    async def test_clean_upload_pii_scan_text_leaves_upload_forced_false_on_the_popup(
        self, monkeypatch, audit_dir,
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(*args, **kwargs):
            captured.update(kwargs)
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file", upload_pii_scan_text="nothing sensitive here",
        ))

        assert captured["upload_forced"] is False

    async def test_flagged_content_overrides_a_matching_auto_accept_rule(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "parent_folder_allowlist")))
        popup_calls = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file", upload_pii_scan_text=self.PII_TEXT,
        ))

        assert result is FILTERED
        assert popup_calls == [1]  # the popup was NOT skipped, despite auto_ok
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"  # not "auto_accepted"
        assert entries[0]["pii_detected"] is True

    async def test_matching_rule_without_flagged_content_still_auto_accepts_silently(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "parent_folder_allowlist")))
        popup_calls = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (popup_calls.append(1) or "deny", None))

        result = await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file", upload_pii_scan_text="nothing sensitive here",
        ))

        assert result is FILTERED
        assert popup_calls == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["pii_detected"] is False

    async def test_write_content_flags_still_computed_independently(self, monkeypatch, audit_dir):
        # upload_pii_scan_text and details_text are scanned separately --
        # confirms adding the real gate didn't remove the existing
        # informational write_content_flags signal (TestWriteContentFlags).
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["write_content_flags"] = write_content_flags
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file",
            details_text=self.PII_TEXT, upload_pii_scan_text=self.PII_TEXT,
        ))

        assert captured["write_content_flags"] == ["IBAN (bank account number)"]


class TestRequestFingerprint:
    """seen_count: AuditLogger.recent_matches(connector, tool, summary),
    computed once per gated_call and forwarded to both popup functions."""

    async def test_first_time_request_has_zero_seen_count(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["seen_count"] = seen_count
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        await gate.gated_call(**base_kwargs(gate="review"))

        assert captured["seen_count"] == 0

    async def test_repeated_approval_increments_seen_count(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        # Two prior approvals of the exact same (connector, tool, summary).
        await gate.gated_call(**base_kwargs(gate="review"))
        await gate.gated_call(**base_kwargs(gate="review"))

        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["seen_count"] = seen_count
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)
        await gate.gated_call(**base_kwargs(gate="review"))

        assert captured["seen_count"] == 2

    async def test_different_summary_does_not_count_toward_seen_count(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        await gate.gated_call(**base_kwargs(gate="review", summary="from bob@example.com"))

        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["seen_count"] = seen_count
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)
        await gate.gated_call(**base_kwargs(gate="review", summary="from alice@example.com"))

        assert captured["seen_count"] == 0

    async def test_seen_count_forwarded_to_show_popup_too(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))

        await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["seen_count"] = seen_count
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)
        await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        assert captured["seen_count"] == 1

    async def test_rejected_prior_call_does_not_count(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("deny", None))

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review"))

        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["seen_count"] = seen_count
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)
        await gate.gated_call(**base_kwargs(gate="review"))

        assert captured["seen_count"] == 0


class TestWriteContentFlags:
    """The separate, informational-only signal computed for the popup
    (write) gate -- see gate.py's write_content_flags comment. Distinct
    from pii_categories (TestPIIGate): no confirmation gate, never touches
    AuditEntry.pii_detected."""

    async def test_flags_computed_from_details_and_forwarded_to_show_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["write_content_flags"] = write_content_flags
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="gmail_create_draft",
            details_text="Please wire the deposit to DE89370400440532013000.",
        ))

        assert captured["write_content_flags"] == ["IBAN (bank account number)"]

    async def test_no_flags_when_content_has_nothing_flaggable(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["write_content_flags"] = write_content_flags
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="gmail_create_draft", details_text="See you at 3pm tomorrow.",
        ))

        assert captured["write_content_flags"] == []

    async def test_review_gate_call_succeeds_without_write_content_flags_kwarg(self, monkeypatch, audit_dir):
        # show_read_popup's signature has no write_content_flags param at
        # all (it's popup-gate only, unlike pii_categories/visibility,
        # which are read-gate signals) -- if gated_call's review branch
        # ever tried to pass it, this call would raise a TypeError.
        # Succeeding here is the assertion.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        result = await gate.gated_call(**base_kwargs(
            gate="review", details_text="full body here",
        ))

        assert result is FILTERED

    async def test_flags_never_affect_pii_detected_audit_field(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="gmail_create_draft",
            details_text="Please wire the deposit to DE89370400440532013000.",
        ))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["pii_detected"] is False  # write_content_flags never feeds this field

    async def test_disabling_pii_detection_also_suppresses_write_content_flags(self, monkeypatch, audit_dir):
        # write_content_flags calls the same detect_pii_categories() entry
        # point, which already respects the menu-bar enable/disable toggle
        # -- no separate toggle needed for this signal.
        from privacyfence import pii_detector
        pii_detector._REGISTRY.get().enabled = False
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["write_content_flags"] = write_content_flags
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="gmail_create_draft",
            details_text="Please wire the deposit to DE89370400440532013000.",
        ))

        assert captured["write_content_flags"] == []


    async def test_write_content_scan_text_replaces_details_for_the_flags_only(self, monkeypatch, audit_dir):
        # gmail's draft tools show the user's signature (their own phone
        # number) in details but scan only the drafted body.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["details"] = details
            captured["write_content_flags"] = write_content_flags
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        await gate.gated_call(**base_kwargs(
            gate="popup", tool="gmail_create_draft",
            details_text="See you then.\n\n-- \nIBAN DE89370400440532013000",
            write_content_scan_text="See you then.",
        ))

        assert "DE89370400440532013000" in captured["details"]
        assert captured["write_content_flags"] == []


class TestTempAccept:
    """The 5-minute, in-memory-only grace window that used to require a
    distinct "Allow for 5 min" popup button -- for the operations expected
    to be called repeatedly against the same file in quick succession
    (auto_accept.TEMP_ACCEPT_ELIGIBLE_OPERATIONS), it's now armed as a side
    effect of a plain "accept" (Allow once) whenever a file_key resolves,
    with no separate choice offered. show_popup itself only ever returns
    'accept' or 'deny' now (see approval_window.py); gate.py is what decides
    whether an 'accept' also registers the grace window (auto_accept.
    register_temp_accept, a bare module-level function, not an
    evaluator method).
    """

    SHEETS_ARGS = {"spreadsheet_id": "sheet-1", "range_a1": "A1:B2"}

    async def test_show_popup_receives_temp_accept_eligible_true_for_eligible_op_with_file_key(
        self, monkeypatch, audit_dir
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["temp_accept_eligible"] = temp_accept_eligible
            return "deny", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(
                gate="popup", connector="drive", tool="drive_sheets_write_range", args=self.SHEETS_ARGS,
            ))

        assert captured["temp_accept_eligible"] is True

    async def test_show_popup_receives_temp_accept_eligible_false_for_ineligible_op(
        self, monkeypatch, audit_dir
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["temp_accept_eligible"] = temp_accept_eligible
            return "deny", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        assert captured["temp_accept_eligible"] is False

    async def test_show_popup_receives_temp_accept_eligible_false_when_file_key_missing(
        self, monkeypatch, audit_dir
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["temp_accept_eligible"] = temp_accept_eligible
            return "deny", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(
                gate="popup", connector="drive", tool="drive_sheets_write_range", args={"range_a1": "A1:B2"},
            ))

        assert captured["temp_accept_eligible"] is False

    async def test_accept_on_eligible_op_registers_temp_accept_and_audits(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        registered = capture_temp_accepts(monkeypatch)
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))

        result = await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range", args=self.SHEETS_ARGS,
        ))

        assert result is FILTERED
        assert registered == [("sheets.write_range", "sheet-1")]
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_temp_session"
        assert entries[0]["auto_accept_rule"] == "session_temp_accept"

    async def test_second_write_to_same_file_auto_accepts_without_a_second_popup(
        self, monkeypatch, audit_dir
    ):
        # Real (unmocked) auto-accept evaluation and real (unmocked) temp-accept state -- an
        # empty v2 store never matches, so the only way the second call can auto-accept is the
        # first call's own real register_temp_accept()/is_temp_accepted() round trip.
        popup_calls = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))

        result1 = await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range", args=self.SHEETS_ARGS,
        ))
        result2 = await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range", args=self.SHEETS_ARGS,
        ))

        assert result1 is FILTERED
        assert result2 is FILTERED
        assert len(popup_calls) == 1  # second call skipped the popup entirely

        entries = read_audit_entries(audit_dir)
        decisions = sorted(e["decision"] for e in entries)
        assert decisions == ["accepted_via_temp_session", "auto_accepted"]

    async def test_a_different_spreadsheet_still_shows_its_own_popup(self, monkeypatch, audit_dir):
        popup_calls = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))

        await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range", args=self.SHEETS_ARGS,
        ))
        await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range",
            args={"spreadsheet_id": "sheet-2", "range_a1": "A1:B2"},
        ))

        assert len(popup_calls) == 2

    async def test_accept_for_ineligible_op_audits_as_plain_approved(
        self, monkeypatch, audit_dir
    ):
        # No file_key resolves for an ineligible operation, so a plain
        # accept must never register a temp accept or use the
        # accepted_via_temp_session decision -- it's an ordinary approval.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))

        result = await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"

    async def test_pii_shaped_content_does_not_gate_a_temp_accept(self, monkeypatch, audit_dir):
        # The write (popup) gate never scans for PII -- see TestPopupGateWrites
        # below -- so PII-shaped content in a temp-accept-eligible write must
        # register the temp accept exactly as any other content would, with
        # no confirmation popup and no "pii_detected" in the audit entry.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        registered = capture_temp_accepts(monkeypatch)
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))
        confirm_calls = []
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda *a, **k: confirm_calls.append(1) or True)

        result = await gate.gated_call(**base_kwargs(
            gate="popup", connector="drive", tool="drive_sheets_write_range", args=self.SHEETS_ARGS,
            details_text="Please wire the deposit to DE89370400440532013000.",
        ))

        assert result is FILTERED
        assert confirm_calls == []
        assert registered == [("sheets.write_range", "sheet-1")]
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_temp_session"
        assert entries[0]["pii_detected"] is False


class TestPIIGate:
    """gate.py runs pii_detector.detect_pii_categories() over ``details``
    before the review (read) popup only -- see TestPopupGateWrites for the
    write gate, which never scans. A match forces a second, explicit
    confirmation dialog on top of the popup's own Allow once/Always allow --
    declining it is treated as a full deny, same as clicking Deny on the
    original popup.
    """

    PII_TEXT = "Please wire the deposit to DE89370400440532013000, thanks."

    async def test_read_popup_receives_detected_categories(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["pii_categories"] = pii_categories
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert captured["pii_categories"] == ["IBAN (bank account number)"]

    async def test_read_popup_receives_empty_list_when_no_pii(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["pii_categories"] = pii_categories
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review", details_text="nothing sensitive here"))

        assert captured["pii_categories"] == []

    async def test_no_pii_never_shows_confirmation_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        confirm_calls = []
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda *a, **k: confirm_calls.append(1) or True)

        result = await gate.gated_call(**base_kwargs(gate="review", details_text="nothing sensitive here"))

        assert result is FILTERED
        assert confirm_calls == []

    async def test_pii_confirmed_returns_data_and_audits_pii_detected(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"
        assert entries[0]["pii_detected"] is True

    async def test_pii_declined_denies_the_whole_request(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: False)

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"
        assert entries[0]["pii_detected"] is True

    async def test_non_pii_deny_audits_pii_detected_false(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("deny", None))

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review", details_text="nothing sensitive here"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["pii_detected"] is False

    async def test_pii_confirmation_happens_before_accept_all_rule_confirmation(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("i_am_sender", None, "gmail_get_message")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 0))
        call_order = []
        monkeypatch.setattr(
            gate, "show_pii_confirmation_popup",
            lambda categories: call_order.append("pii") or True,
        )
        monkeypatch.setattr(
            gate, "show_rule_confirmation_popup",
            lambda description, *, sensitive=False: call_order.append("rule") or True,
        )
        monkeypatch.setattr(gate, "add_policy_v2_rules", lambda rules: True)

        result = await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert result is FILTERED
        assert call_order == ["pii", "rule"]
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "accepted_via_accept_all"
        assert entries[0]["pii_detected"] is True

    async def test_declining_pii_confirmation_on_accept_all_skips_rule_creation(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("i_am_sender", None, "gmail_get_message")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: False)
        rule_confirm_calls = []
        monkeypatch.setattr(
            gate, "show_rule_confirmation_popup",
            lambda description, *, sensitive=False: rule_confirm_calls.append(1) or True,
        )
        added = capture_added_rules(monkeypatch)

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert rule_confirm_calls == []  # never reached: PII confirmation already denied
        assert added == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"

    async def test_pii_detection_overrides_a_matching_auto_accept_rule(self, monkeypatch, audit_dir):
        # Auto-accept rules are scoped to metadata (sender domain, folder,
        # "I am the organizer"), not content -- a rule that would otherwise
        # silently pass this through must still stop for human review when
        # the content itself contains likely PII.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert result is FILTERED
        assert popup_calls == [1]  # the popup was NOT skipped, despite auto_ok
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"  # not "auto_accepted"
        assert entries[0]["auto_accept_rule"] == ""
        assert entries[0]["pii_detected"] is True

    async def test_pii_override_still_requires_its_own_confirmation_and_can_be_denied(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: False)

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"
        assert entries[0]["pii_detected"] is True

    async def test_matching_rule_without_pii_still_auto_accepts_silently(self, monkeypatch, audit_dir):
        # Confirms the override is specific to PII-flagged content -- an
        # otherwise-identical rule match with no PII in the content still
        # takes the silent fast path, exactly as before this feature existed.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "deny", None))

        result = await gate.gated_call(**base_kwargs(gate="review", details_text="nothing sensitive here"))

        assert result is FILTERED
        assert popup_calls == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["pii_detected"] is False


class TestPersonalDataReads:
    """A scoped token with ``allow_personal_data_reads`` lets the tools in ``PERSONAL_DATA_READ_TOOLS``
    auto-accept despite a PII finding, through one of its own rules, and nothing else."""

    PII_TEXT = "Please wire the deposit to DE89370400440532013000, thanks."

    @staticmethod
    def _install(monkeypatch, *, predicate="trusted_sender_domain", value=("example.com",),
                 operation="gmail.read_thread") -> PolicyRule:
        rule = policy_store.merge_rules([PolicyRule(
            id="", predicate=predicate, value=list(value), operations=frozenset({operation}),
        )])[0]
        monkeypatch.setattr(gate, "get_policy_v2_store_rules", lambda: [rule])
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        return rule

    @staticmethod
    def _token(rule: PolicyRule, tool: str, *, reads: bool = True, exports: bool = False) -> ScopedToken:
        return dataclasses.replace(
            _scoped_token(rules=(rule,), tools=(tool,)),
            allow_personal_data_reads=reads, allow_personal_data=exports,
        )

    @staticmethod
    def _thread(**overrides):
        return gate.gated_call(**base_kwargs(
            tool="gmail_get_thread", raw_data=SimpleNamespace(sender="alice@example.com"),
            args={"thread_id": "t1"}, pii_scan_text=TestPersonalDataReads.PII_TEXT, **overrides,
        ))

    @staticmethod
    def _search(**overrides):
        return gate.gated_call(**base_kwargs(
            connector="slack", tool="slack_search_messages",
            raw_data=[SimpleNamespace(channel_id="C1")], args={"query": "x"},
            pii_scan_text=TestPersonalDataReads.PII_TEXT, **overrides,
        ))

    async def test_flagged_token_lets_personal_data_through_a_gmail_thread_read(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "gmail_get_thread")):
            result = await self._thread()

        assert result is FILTERED
        assert popups == []

    async def test_flagged_token_lets_personal_data_through_a_slack_search(self, monkeypatch, audit_dir):
        rule = self._install(
            monkeypatch, predicate="approved_channel_all_results", value=("C1",), operation="slack.read_messages",
        )

        with scoped_tokens.token_scope(self._token(rule, "slack_search_messages")):
            result = await self._search()

        assert result is FILTERED
        assert read_audit_entries(audit_dir)[0]["decision"] == "auto_accepted"

    async def test_flagged_token_lets_personal_data_through_a_drive_file_content_read(self, monkeypatch, audit_dir):
        rule = self._install(
            monkeypatch, predicate="approved_folder", value=("f1",), operation="drive.read_file_contents",
        )
        kwargs = base_kwargs(
            connector="drive", tool="drive_get_file_content", raw_data=SimpleNamespace(parent_ids=["f1"]),
            args={"file_id": "d1"}, pii_scan_text=self.PII_TEXT,
        )

        with scoped_tokens.token_scope(self._token(rule, "drive_get_file_content")):
            assert await gate.gated_call(**kwargs) is FILTERED

        assert read_audit_entries(audit_dir)[0]["decision"] == "auto_accepted"

        with scoped_tokens.token_scope(self._token(rule, "drive_get_file_content", reads=False)):
            with pytest.raises(gate.GateDeniedError, match="Drive file content reads"):
                await gate.gated_call(**kwargs)

    async def test_flagged_token_lets_personal_data_through_a_drive_revision_read(self, monkeypatch, audit_dir):
        rule = self._install(
            monkeypatch, predicate="approved_folder", value=("f1",), operation="drive.read_file_contents",
        )
        kwargs = base_kwargs(
            connector="drive", tool="drive_get_revision_content",
            raw_data=SimpleNamespace(file=SimpleNamespace(parent_ids=["f1"])),
            args={"file_id": "d1", "revision_id": "r1"}, pii_scan_text=self.PII_TEXT,
        )

        with scoped_tokens.token_scope(self._token(rule, "drive_get_revision_content")):
            assert await gate.gated_call(**kwargs) is FILTERED

        assert read_audit_entries(audit_dir)[0]["decision"] == "auto_accepted"

        with scoped_tokens.token_scope(self._token(rule, "drive_get_revision_content", reads=False)):
            with pytest.raises(gate.GateDeniedError, match="Drive file version reads"):
                await gate.gated_call(**kwargs)

    async def test_flagged_token_lets_personal_data_through_a_sheets_values_read(self, monkeypatch, audit_dir):
        rule = self._install(
            monkeypatch, predicate="approved_folder", value=("f1",), operation="sheets.read_values",
        )
        kwargs = base_kwargs(
            connector="drive", tool="drive_sheets_get_values",
            raw_data={"file": SimpleNamespace(parent_ids=["f1"]), "values": [], "formatting": None},
            args={"spreadsheet_id": "s1", "range_a1": "A1:B2"}, pii_scan_text=self.PII_TEXT,
        )

        with scoped_tokens.token_scope(self._token(rule, "drive_sheets_get_values")):
            assert await gate.gated_call(**kwargs) is FILTERED

        assert read_audit_entries(audit_dir)[0]["decision"] == "auto_accepted"

        with scoped_tokens.token_scope(self._token(rule, "drive_sheets_get_values", reads=False)):
            with pytest.raises(gate.GateDeniedError, match="Sheets value reads"):
                await gate.gated_call(**kwargs)

    async def test_token_without_the_flag_is_denied(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "gmail_get_thread", reads=False)):
            with pytest.raises(gate.GateDeniedError, match="scoped token") as denied:
                await self._thread()

        # The denial names the reads allowance, not only the exports one.
        assert "Gmail message and thread reads" in str(denied.value)
        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_unscoped_call_keeps_the_scan(self, monkeypatch, audit_dir):
        self._install(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with pytest.raises(RuntimeError):
            await self._thread()

        assert len(popups) == 1

    async def test_revoked_scope_keeps_the_scan(self, monkeypatch, audit_dir):
        self._install(monkeypatch)
        revoked = dataclasses.replace(scoped_tokens.REVOKED_SCOPE, allow_personal_data_reads=True)
        ctx = ReviewContext(connector="gmail", tool="gmail_get_thread", args={}, raw_data=None)

        with scoped_tokens.token_scope(revoked):
            assert gate._personal_data_rule("gmail_get_thread", "gmail.read_thread", ctx) is None

    async def test_exports_flag_does_not_lift_reads(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)

        with scoped_tokens.token_scope(self._token(rule, "gmail_get_thread", reads=False, exports=True)):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._thread()

    async def test_reads_flag_does_not_lift_exports(self, monkeypatch, audit_dir):
        rule = TestPersonalDataRules._install(monkeypatch)
        token = dataclasses.replace(
            _scoped_token(rules=(rule,), tools=("grist_export_records",)),
            allow_personal_data_reads=True,
        )

        with scoped_tokens.token_scope(token):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await gate.gated_call(**base_kwargs(
                    connector="grist", tool="grist_export_records", args={"doc_id": "doc1"},
                    pii_scan_text=self.PII_TEXT,
                ))

    async def test_flagged_token_still_needs_a_matching_rule(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)
        elsewhere = dataclasses.replace(rule, id="r-other", value=["other.example"])
        other = dataclasses.replace(self._token(rule, "gmail_get_thread"), rules=_token_rows([elsewhere]))

        with scoped_tokens.token_scope(other):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._thread()

        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_audit_entry_records_pii_detected_and_the_rule(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)

        with scoped_tokens.token_scope(self._token(rule, "gmail_get_thread")):
            await self._thread()

        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["rule_id"] == rule.id
        assert entry["pii_detected"] is True
        assert entry["pii_categories"] == ["IBAN (bank account number)"]


class TestPersonalDataRules:
    """A scoped token with ``allow_personal_data`` lets the tools in ``PERSONAL_DATA_RULE_TOOLS``
    auto-accept despite a PII finding, through one of its own rules (ADR 0173), and nothing else.
    An unscoped call, a token without the flag and a revoked token keep the scan."""

    PII_TEXT = "Please wire the deposit to DE89370400440532013000, thanks."

    @staticmethod
    def _install(monkeypatch, *, predicate="grist.document", value=("doc1",), operation="grist.read_records",
                 ) -> PolicyRule:
        rule = policy_store.merge_rules([PolicyRule(
            id="", predicate=predicate, value=list(value), operations=frozenset({operation}),
        )])[0]
        monkeypatch.setattr(gate, "get_policy_v2_store_rules", lambda: [rule])
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        return rule

    @staticmethod
    def _token(rule: PolicyRule, tool: str, *, allow_personal_data: bool = True) -> ScopedToken:
        return dataclasses.replace(
            _scoped_token(rules=(rule,), tools=(tool,)), allow_personal_data=allow_personal_data,
        )

    @staticmethod
    def _call(tool: str = "grist_export_records", **overrides):
        return gate.gated_call(**base_kwargs(
            connector="grist", tool=tool, gate="review", args={"doc_id": "doc1"}, **overrides,
        ))

    async def test_flagged_token_lets_personal_data_through_export(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "grist_export_records")):
            result = await self._call(pii_scan_text=self.PII_TEXT)

        assert result is FILTERED
        assert popups == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["rule_id"] == rule.id
        assert entry["pii_detected"] is True
        assert entry["pii_categories"] == ["IBAN (bank account number)"]

    async def test_flagged_token_lets_personal_data_through_in_an_unattended_session(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)

        with gate.unattended_scope(True), scoped_tokens.token_scope(self._token(rule, "grist_export_records")):
            result = await self._call(pii_scan_text=self.PII_TEXT)

        assert result is FILTERED
        assert read_audit_entries(audit_dir)[0]["decision"] == "auto_accepted"

    async def test_unscoped_call_never_lets_personal_data_through(self, monkeypatch, audit_dir):
        self._install(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with pytest.raises(RuntimeError):
            await self._call(pii_scan_text=self.PII_TEXT)

        assert len(popups) == 1

    async def test_token_without_flag_keeps_the_scan(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "grist_export_records", allow_personal_data=False)):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._call(pii_scan_text=self.PII_TEXT)

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_revoked_scope_keeps_the_scan(self, monkeypatch, audit_dir):
        self._install(monkeypatch)
        revoked = dataclasses.replace(scoped_tokens.REVOKED_SCOPE, allow_personal_data=True)
        ctx = ReviewContext(connector="grist", tool="grist_export_records", args={"doc_id": "doc1"}, raw_data=None)

        with scoped_tokens.token_scope(scoped_tokens.REVOKED_SCOPE):
            assert gate._personal_data_rule("grist_export_records", "grist.read_records", ctx) is None
        # Even a revoked scope that somehow carried the flag has no rules to match.
        with scoped_tokens.token_scope(revoked):
            assert gate._personal_data_rule("grist_export_records", "grist.read_records", ctx) is None

    async def test_flag_does_not_widen_a_token_to_rules_it_does_not_carry(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)
        elsewhere = dataclasses.replace(rule, id="r-other", value=["doc2"])
        other = dataclasses.replace(self._token(rule, "grist_export_records"), rules=_token_rows([elsewhere]))

        with scoped_tokens.token_scope(other):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._call(pii_scan_text=self.PII_TEXT)

        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_flag_does_not_apply_to_grist_get_records(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "grist_get_records")):
            with pytest.raises(gate.GateDeniedError, match="scoped token") as err:
                await self._call("grist_get_records", pii_scan_text=self.PII_TEXT)

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]
        # A rule covers the call; the personal-data scan is what stopped it, and the text says so.
        assert "personal data (IBAN (bank account number))" in str(err.value)
        assert "none of the token's rules" not in str(err.value)

    async def test_unattended_denial_for_personal_data_names_the_scan_not_a_missing_rule(
        self, monkeypatch, audit_dir,
    ):
        self._install(monkeypatch)

        with gate.unattended_scope(True):
            with pytest.raises(gate.GateDeniedError) as err:
                await self._call("grist_get_records", pii_scan_text=self.PII_TEXT)

        assert "personal data (IBAN (bank account number))" in str(err.value)
        assert "no auto-accept rule" not in str(err.value)
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_unattended"]

    async def test_flag_applies_to_jira_export_issues(self, monkeypatch, audit_dir):
        rule = self._install(
            monkeypatch, predicate="approved_project_keys_all_results", value=("ENG",), operation="jira.read_issue",
        )
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "jira_export_issues")):
            result = await gate.gated_call(**base_kwargs(
                connector="jira", tool="jira_export_issues", gate="review",
                raw_data=[SimpleNamespace(key="ENG-1")], args={"jql": "project = ENG"},
                pii_scan_text=self.PII_TEXT,
            ))

        assert result is FILTERED
        assert popups == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["rule_id"] == rule.id
        assert entry["pii_detected"] is True

    @pytest.mark.parametrize("content_reaches_result", [True, False])
    async def test_jira_download_is_not_lifted_by_either_personal_data_flag(
        self, monkeypatch, audit_dir, content_reaches_result,
    ):
        rule = self._install(
            monkeypatch, predicate="approved_project_keys", value=("PROJ",), operation="jira.download_attachment",
        )
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))
        token = dataclasses.replace(
            self._token(rule, "jira_download_attachment", allow_personal_data=True),
            allow_personal_data_reads=True,
        )

        with scoped_tokens.token_scope(token):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await gate.gated_call(**base_kwargs(
                    connector="jira", tool="jira_download_attachment", gate="review",
                    raw_data={"key": "PROJ-1"},
                    args={"issue_key": "PROJ-1", "attachment_name": "a.html"},
                    pii_scan_text=self.PII_TEXT, content_reaches_result=content_reaches_result,
                ))

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    @classmethod
    def _install_drive_folder(cls, monkeypatch) -> PolicyRule:
        return cls._install(
            monkeypatch, predicate="approved_folder", value=("fold1",), operation="drive.download_file",
        )

    @staticmethod
    def _drive_download(**overrides):
        return gate.gated_call(**base_kwargs(
            connector="drive", tool="drive_download_file", gate="review",
            raw_data=SimpleNamespace(parent_ids=["fold1"]), args={"file_id": "f1"},
            pii_scan_text=TestPersonalDataRules.PII_TEXT, **overrides,
        ))

    async def test_flag_applies_to_drive_download_delivered_as_a_file(self, monkeypatch, audit_dir):
        rule = self._install_drive_folder(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "drive_download_file")):
            result = await self._drive_download()

        assert result is FILTERED
        assert popups == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["rule_id"] == rule.id
        assert entry["pii_detected"] is True

    async def test_inline_download_keeps_the_scan_with_only_the_exports_flag(self, monkeypatch, audit_dir):
        rule = self._install_drive_folder(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "drive_download_file")):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._drive_download(content_reaches_result=True)

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    def _reads_only_download_token(self, rule: PolicyRule) -> ScopedToken:
        return dataclasses.replace(
            self._token(rule, "drive_download_file", allow_personal_data=False), allow_personal_data_reads=True,
        )

    async def test_reads_flag_lets_an_inline_download_through(self, monkeypatch, audit_dir):
        rule = self._install_drive_folder(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._reads_only_download_token(rule)):
            result = await self._drive_download(content_reaches_result=True)

        assert result is FILTERED
        assert popups == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["pii_detected"] is True
        assert entry["rule_id"] == rule.id

    async def test_reads_flag_alone_does_not_lift_a_download_delivered_as_a_link(self, monkeypatch, audit_dir):
        rule = self._install_drive_folder(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._reads_only_download_token(rule)):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._drive_download(content_reaches_result=False)

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    @classmethod
    def _install_confluence_space(cls, monkeypatch) -> PolicyRule:
        return cls._install(
            monkeypatch, predicate="approved_space_keys", value=("ENG",), operation="confluence.download_attachment",
        )

    @staticmethod
    def _confluence_download(**overrides):
        raw = overrides.pop("raw_data", {"space_key": "ENG"})
        return gate.gated_call(**base_kwargs(
            connector="confluence", tool="confluence_download_attachment", gate="review",
            raw_data=raw, args={"page_id": "p1", "attachment_name": "report.pdf"},
            pii_scan_text=TestPersonalDataRules.PII_TEXT, **overrides,
        ))

    def _reads_only_confluence_token(self, rule: PolicyRule) -> ScopedToken:
        return dataclasses.replace(
            self._token(rule, "confluence_download_attachment", allow_personal_data=False),
            allow_personal_data_reads=True,
        )

    async def test_flag_applies_to_confluence_download_delivered_as_a_link(self, monkeypatch, audit_dir):
        rule = self._install_confluence_space(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "confluence_download_attachment")):
            result = await self._confluence_download()

        assert result is FILTERED
        assert popups == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["rule_id"] == rule.id
        assert entry["allowed_by"] == "token_rule"
        assert entry["pii_detected"] is True

    async def test_confluence_inline_download_keeps_the_scan_with_only_the_exports_flag(self, monkeypatch, audit_dir):
        rule = self._install_confluence_space(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "confluence_download_attachment")):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._confluence_download(content_reaches_result=True)

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_reads_flag_lets_an_inline_confluence_download_through(self, monkeypatch, audit_dir):
        rule = self._install_confluence_space(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._reads_only_confluence_token(rule)):
            result = await self._confluence_download(content_reaches_result=True)

        assert result is FILTERED
        assert popups == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["pii_detected"] is True
        assert entry["rule_id"] == rule.id
        assert entry["allowed_by"] == "token_rule"

    async def test_reads_flag_alone_does_not_lift_a_confluence_download_delivered_as_a_link(self, monkeypatch, audit_dir):
        rule = self._install_confluence_space(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._reads_only_confluence_token(rule)):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await self._confluence_download(content_reaches_result=False)

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_reads_flag_does_not_lift_an_inline_confluence_download_from_an_uncovered_space(
        self, monkeypatch, audit_dir,
    ):
        rule = self._install_confluence_space(monkeypatch)
        popups = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._reads_only_confluence_token(rule)):
            with pytest.raises(gate.GateDeniedError):
                await self._confluence_download(
                    raw_data={"space_key": "OPS"}, content_reaches_result=True,
                )

        assert popups == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    @pytest.mark.parametrize(
        ("scope_kind", "delivery", "expected"),
        [
            ("none", "inline_base64", False),
            ("revoked", "inline_base64", False),
            ("reads", "inline_base64", True),
            ("reads", "staged_link", False),
            ("both", "inline_base64", False),
            ("exports", "inline_base64", False),
        ],
    )
    def test_reads_only_inline_download_predicate(self, scope_kind, delivery, expected):
        base = _scoped_token(tools=("confluence_download_attachment",))
        scopes = {
            "reads": dataclasses.replace(base, allow_personal_data_reads=True, allow_personal_data=False),
            "both": dataclasses.replace(base, allow_personal_data_reads=True, allow_personal_data=True),
            "exports": dataclasses.replace(base, allow_personal_data_reads=False, allow_personal_data=True),
        }
        if scope_kind == "none":
            assert gate.reads_only_inline_download(delivery) is expected
        elif scope_kind == "revoked":
            with scoped_tokens.token_scope(scoped_tokens.REVOKED_SCOPE):
                assert gate.reads_only_inline_download(delivery) is expected
        else:
            with scoped_tokens.token_scope(scopes[scope_kind]):
                assert gate.reads_only_inline_download(delivery) is expected

    def test_denial_text_names_confluence_attachment_downloads(self):
        text = gate._pii_denial_text("this call uses a scoped token", ["email"])
        assert "Drive file and Confluence attachment downloads" in text

    async def test_flagged_token_lets_a_peek_page_upload_with_pii_through(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch, predicate="peek.page", value=("dash",), operation="peek.upload_page")
        popups = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (popups.append(a) or "deny", None))

        with scoped_tokens.token_scope(self._token(rule, "peek_upload_page")):
            await gate.gated_call(**base_kwargs(
                connector="peek", tool="peek_upload_page", gate="popup",
                args={"slug": "dash", "title": "Dash"}, upload_pii_scan_text=self.PII_TEXT,
            ))

        assert popups == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["rule_id"] == rule.id
        assert entry["pii_detected"] is True

    async def test_no_pii_takes_the_ordinary_path(self, monkeypatch, audit_dir):
        rule = self._install(monkeypatch)

        with scoped_tokens.token_scope(self._token(rule, "grist_export_records")):
            result = await self._call(pii_scan_text="nothing sensitive here")

        assert result is FILTERED
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "auto_accepted"
        assert entry["pii_detected"] is False


class TestPiiCategoriesAndMatchDetailsInAuditLog:
    """pii_categories is always recorded (category labels only -- the same
    thing the popup banner already shows). pii_match_details is the opt-in
    PII-refinement trial capture (pii_detection.audit_match_details), off by
    default: '' unless turned on, and even then only the literal/redacted
    matched text for an approved request -- a fixed placeholder, never the
    matched text, for anything else."""

    PII_TEXT = "Please wire the deposit to DE89370400440532013000, thanks."

    async def test_pii_categories_always_populated_regardless_of_trial_setting(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["pii_categories"] == ["IBAN (bank account number)"]
        assert entries[0]["pii_match_details"] == ""  # trial setting is off by default

    async def test_no_pii_leaves_categories_and_details_empty(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        result = await gate.gated_call(**base_kwargs(gate="review", details_text="nothing sensitive here"))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["pii_categories"] == []
        assert entries[0]["pii_match_details"] == ""

    async def test_approved_request_gets_redacted_match_text_when_trial_setting_on(self, monkeypatch, audit_dir):
        init_pii_detection(True, audit_match_details=True)
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        details = entries[0]["pii_match_details"]
        assert details.startswith("IBAN (bank account number): ")
        assert "DE89370400440532013000" not in details  # value-bearing category -- redacted, not literal
        assert "•" in details

    async def test_denied_request_gets_hidden_placeholder_not_matched_text_when_trial_setting_on(
        self, monkeypatch, audit_dir,
    ):
        init_pii_detection(True, audit_match_details=True)
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: False)

        with pytest.raises(RuntimeError, match="denied"):
            await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "rejected"
        assert entries[0]["pii_match_details"] == "User confirmed: details hidden"
        assert "DE89370400440532013000" not in entries[0]["pii_match_details"]

    async def test_label_category_logs_literal_text_when_approved_and_trial_setting_on(self, monkeypatch, audit_dir):
        init_pii_detection(True, audit_match_details=True)
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(
            gate="review", details_text="Please confirm your salary before Friday.",
        ))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["pii_match_details"] == "Salary/compensation information: salary"

    async def test_auto_accepted_with_no_pii_leaves_match_details_empty_even_with_trial_setting_on(
        self, monkeypatch, audit_dir,
    ):
        init_pii_detection(True, audit_match_details=True)
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("deny", None))  # must never be called

        result = await gate.gated_call(**base_kwargs(gate="review", details_text="nothing sensitive here"))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["pii_match_details"] == ""


class TestPiiAlreadyReviewed:
    """pii_already_reviewed lets a caller that can prove nothing has
    touched this exact content since PrivacyFence's own last write to it
    (connectors/drive.py's own_write_revisions) skip the PII gate's *forced
    confirmation* -- not PII detection itself, and not the ordinary review
    popup when no auto-accept rule matches. See gate.py's module docstring
    ("A second, narrower exception...") for the full reasoning.
    """

    PII_TEXT = "Please wire the deposit to DE89370400440532013000."

    async def test_matching_rule_with_pii_already_reviewed_auto_accepts_silently(
        self, monkeypatch, audit_dir,
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "deny", None))

        result = await gate.gated_call(**base_kwargs(
            gate="review", details_text=self.PII_TEXT, pii_already_reviewed=True,
        ))

        assert result is FILTERED
        assert popup_calls == []  # no popup at all -- same fast path as the no-PII case
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        # Audit trail stays honest about what pii_detector actually found,
        # even though the confirmation step it would normally force here
        # was suppressed.
        assert entries[0]["pii_detected"] is True

    async def test_pii_already_reviewed_without_a_matching_rule_shows_the_ordinary_popup_unflagged(
        self, monkeypatch, audit_dir,
    ):
        # pii_already_reviewed only ever suppresses the *extra* PII
        # confirmation step, never the ordinary review popup itself: with no
        # auto-accept rule matching, the popup still appears -- just without
        # the PII banner or the second "Are you sure?" confirmation.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["pii_categories"] = pii_categories
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)
        confirm_calls = []
        monkeypatch.setattr(
            gate, "show_pii_confirmation_popup",
            lambda categories: confirm_calls.append(categories) or True,
        )

        result = await gate.gated_call(**base_kwargs(
            gate="review", details_text=self.PII_TEXT, pii_already_reviewed=True,
        ))

        assert result is FILTERED
        assert captured["pii_categories"] == []  # no PII banner shown
        assert confirm_calls == []  # no second confirmation forced
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"
        assert entries[0]["pii_detected"] is True

    async def test_pii_already_reviewed_defaults_to_false_and_changes_nothing(
        self, monkeypatch, audit_dir,
    ):
        # Confirms a caller that doesn't pass this parameter at all gets
        # exactly today's behavior -- the override is strictly opt-in.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))
        monkeypatch.setattr(gate, "show_pii_confirmation_popup", lambda categories: True)

        result = await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert result is FILTERED
        assert popup_calls == [1]  # still shown -- pii_already_reviewed defaults False
        entries = read_audit_entries(audit_dir)
        assert entries[0]["pii_detected"] is True

    async def test_pii_already_reviewed_has_no_effect_on_the_write_gate(self, monkeypatch, audit_dir):
        # gate="popup" never computes pii_categories at all (see gate.py's
        # module docstring) -- pii_already_reviewed has nothing to suppress
        # there, and must not accidentally weaken upload_pii_scan_text's own,
        # separate forced confirmation for drive_upload_file.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))
        confirm_calls = []
        monkeypatch.setattr(
            gate, "show_pii_confirmation_popup",
            lambda categories: confirm_calls.append(categories) or True,
        )

        result = await gate.gated_call(**base_kwargs(
            gate="popup", tool="drive_upload_file",
            upload_pii_scan_text=self.PII_TEXT, pii_already_reviewed=True,
        ))

        assert result is FILTERED
        assert confirm_calls == [["IBAN (bank account number)"]]  # still forced


class TestPiiScanText:
    """``pii_scan_text`` lets a caller scan different text than what's shown
    in the popup (``details_text``) -- e.g. an email body without its From/To
    headers, which could otherwise flag PII found only in metadata the
    message itself doesn't actually contain.
    """

    PII_TEXT = "Please wire the deposit to DE89370400440532013000."

    async def test_pii_scan_text_overrides_details_text_for_detection(self, monkeypatch, audit_dir):
        # details_text (shown in the popup) has PII in the "headers", but the
        # caller-supplied pii_scan_text (the actual body) does not.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["pii_categories"] = pii_categories
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(
                gate="review",
                details_text=f"From: {self.PII_TEXT}\n\nnothing sensitive in the body",
                pii_scan_text="nothing sensitive in the body",
            ))

        assert captured["pii_categories"] == []

    async def test_pii_scan_text_can_detect_pii_absent_from_details_text(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["pii_categories"] = pii_categories
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(
                gate="review",
                details_text="nothing sensitive here",
                pii_scan_text=self.PII_TEXT,
            ))

        assert captured["pii_categories"] == ["IBAN (bank account number)"]

    async def test_pii_scan_text_empty_string_skips_detection_even_if_details_has_pii(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["pii_categories"] = pii_categories
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(
                gate="review",
                details_text=self.PII_TEXT,
                pii_scan_text="",
            ))

        assert captured["pii_categories"] == []

    async def test_pii_scan_text_omitted_falls_back_to_details_text(self, monkeypatch, audit_dir):
        # No pii_scan_text passed at all -- same behavior as before this
        # parameter existed.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["pii_categories"] = pii_categories
            return "deny", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(gate="review", details_text=self.PII_TEXT))

        assert captured["pii_categories"] == ["IBAN (bank account number)"]


class TestConcurrentApprovals:
    """_popup_lock is retired: "one dialog at a time" is obsolete, not
    preserved by some other
    mechanism -- several genuinely different gated calls now run their
    interactions concurrently, bounded only by _popup_executor's own worker
    count. This holds even with no deferred registry active (a plain
    native-only install), since the registry isn't what used to provide the
    serialization -- _popup_lock was."""

    async def test_different_requests_run_concurrently(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        concurrent = 0
        max_concurrent = 0

        def fake_show_read_popup(*a, **k):
            nonlocal concurrent, max_concurrent
            concurrent += 1
            max_concurrent = max(max_concurrent, concurrent)
            time.sleep(0.05)
            concurrent -= 1
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        results = await asyncio.gather(*[
            gate.gated_call(**base_kwargs(gate="review", tool=f"gmail_get_message_{i}"))
            for i in range(5)
        ])

        assert results == [FILTERED] * 5
        assert max_concurrent > 1


class TestCoalescing:
    """Coalescing: two concurrent identical gated calls (the
    same connector/tool/args) become one pending approval, not two --
    exercised here with a real WebApprovalUI-backed registry, since
    coalescing is specifically the registry's job (gate.py has no more lock
    to serialize identical concurrent calls with, and doesn't try to)."""

    async def test_two_identical_concurrent_calls_share_one_card_and_decision(
        self, monkeypatch, audit_dir,
    ):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        async def _decide_once_pending():
            deadline = time.monotonic() + 2
            while not registry.list_pending() and time.monotonic() < deadline:
                await asyncio.sleep(0.01)
            pending = registry.list_pending()
            assert len(pending) == 1  # one card, not two, for the identical request
            registry.answer(pending[0].id, "accept")

        # base_kwargs() carries no `args`, so both calls key identically.
        (result_a, result_b), _ = await asyncio.gather(
            asyncio.gather(
                gate.gated_call(**base_kwargs(gate="review", tool="gmail_get_message")),
                gate.gated_call(**base_kwargs(gate="review", tool="gmail_get_message")),
            ),
            _decide_once_pending(),
        )

        assert result_a is FILTERED
        assert result_b is FILTERED
        entries = read_audit_entries(audit_dir)
        assert len(entries) == 2  # each invocation still gets exactly one entry of its own
        assert sorted(e["decision"] for e in entries) == ["approved", "approved"]


class TestApprovalBinding:
    """One approval never releases a request the human did not see (ADR 0175): the ledger and the
    coalescing key hold the agent's whole request and a digest of the card, so a request that
    differs in any argument, or whose shown content changed, gets a card of its own."""

    @staticmethod
    def _registry(monkeypatch, *, hold_window=0.05):
        registry = PendingApprovalRegistry(hold_window=hold_window, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        return registry

    async def _decide_first_pending(self, registry, decision, *, exclude=()):
        """Answer the first pending card whose id is not in ``exclude``, once
        one appears, and return its id."""
        assert await wait_until_async(
            lambda: any(a.id not in exclude for a in registry.list_pending()), timeout=2.0,
        )
        [card] = [a for a in registry.list_pending() if a.id not in exclude]
        registry.answer(card.id, decision)
        return card.id

    @staticmethod
    async def _accept(registry, result):
        """Accept the card a pending result points at and wait for its decision to land."""
        approval = registry.get(result["approval_id"])
        registry.answer(approval.id, "accept")
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)

    @staticmethod
    def _slack():
        client = MagicMock()
        client.resolve_channel_name.return_value = ""
        client.resolve_is_group_dm.return_value = False
        client.resolve_is_self_dm.return_value = False
        client.resolve_user_name.return_value = ""
        client.send_message.return_value = {"ok": True, "ts": "1", "channel_id": "C1"}
        connector = SlackConnector(client)
        connector.my_email = "me@example.com"
        return connector, client

    @staticmethod
    def _send(dispatcher, text):
        return dispatcher.call("s1", "slack", "slack_send_message", {"channel_id": "C1", "text": text, "reason": "r"})

    async def test_approved_write_is_not_redeemable_with_different_content(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch)
        connector, client = self._slack()
        dispatcher = McpDispatcher(lambda: {"slack": connector})

        first = await self._send(dispatcher, "a")
        assert first["status"] == "approval_pending"
        await self._accept(registry, first)

        second = await self._send(dispatcher, "b")

        assert second["status"] == "approval_pending"
        assert second["approval_id"] != first["approval_id"]
        assert all(call.args[1] != "b" for call in client.send_message.call_args_list)
        registry.answer(second["approval_id"], "deny")

    async def test_identical_reissue_collects_the_decision(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch)
        connector, client = self._slack()
        dispatcher = McpDispatcher(lambda: {"slack": connector})

        first = await self._send(dispatcher, "a")
        await self._accept(registry, first)
        await self._send(dispatcher, "a")

        client.send_message.assert_called_once_with("C1", "a", "")
        entries = read_audit_entries(audit_dir)
        assert [e["decision"] for e in entries] == ["approval_pending", "approved"]
        assert entries[0]["request_id"] == entries[1]["request_id"]

    async def test_a_changed_request_arg_not_on_the_card_still_needs_its_own_card(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch)
        kwargs = base_kwargs(gate="popup", tool="gmail_create_draft", args={"id": "1"})

        with gate.request_args_scope({"id": "1", "extra": "a"}):
            first = await gated_call_or_pending(**kwargs)
        assert first["status"] == "approval_pending"
        await self._accept(registry, first)

        with gate.request_args_scope({"id": "1", "extra": "b"}):
            second = await gated_call_or_pending(**kwargs)

        assert second["status"] == "approval_pending"
        assert second["approval_id"] != first["approval_id"]
        registry.answer(second["approval_id"], "deny")

    async def test_identical_gmail_draft_reissue_collects_the_decision(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch)
        client = MagicMock()
        connector = GmailConnector(client)
        connector.my_email = "me@example.com"
        client.get_message.return_value = GmailMessage(id="m1", thread_id="t1", subject="x", sender="alice@example.com")
        client.create_draft.return_value = {"draft_id": "d1"}
        client.resolve_send_as.return_value = SendAsAlias(
            "me@example.com", "Me", "<div>Ada Lovelace</div>", is_default=True, is_primary=True,
        )
        dispatcher = McpDispatcher(lambda: {"gmail": connector})
        args = {
            "to": "alice@example.com", "subject": "Hi", "body": "See you then.",
            "include_signature": True, "reason": "r",
        }

        first = await dispatcher.call("s1", "gmail", "gmail_create_draft", dict(args))
        assert first["status"] == "approval_pending"
        await self._accept(registry, first)
        await dispatcher.call("s1", "gmail", "gmail_create_draft", dict(args))

        client.create_draft.assert_called_once()
        assert registry.list_pending() == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["approval_pending", "approved"]

    async def test_identical_grist_import_reissue_collects_the_decision(self, monkeypatch, audit_dir, tmp_path):
        registry = self._registry(monkeypatch)
        client = MagicMock()
        client.host = "docs.getgrist.com"
        client.list_columns.return_value = [GristColumn("Name", "Name", "Text", False)]
        client.add_records.return_value = [1]
        connector = GristConnector(client)
        doc_id = "8CAN8gKdxY7zAbCdEfGh12"
        client.get_document.return_value = SimpleNamespace(
            id=doc_id, name="Budget", workspace="Home", team="Acme",
        )
        from privacyfence import local_files
        from privacyfence.principal import LOCAL_PRINCIPAL
        from privacyfence.upload_staging import get_upload_staging_store

        store = get_upload_staging_store()
        token = store.create_slot(LOCAL_PRINCIPAL, "people.csv", max_bytes=1_000_000)
        store.fill(token, LOCAL_PRINCIPAL.id, [b"Name\nAda\n"])
        dispatcher = McpDispatcher(lambda: {"grist": connector})
        args = {
            "doc_id": doc_id, "table_id": "Contacts", "upload_id": local_files._encode_token(token),
            "reason": "r",
        }

        with local_files.call_context():
            first = await dispatcher.call("s1", "grist", "grist_import_csv", dict(args))
        assert first["status"] == "approval_pending"
        await self._accept(registry, first)
        with local_files.call_context():
            await dispatcher.call("s1", "grist", "grist_import_csv", dict(args))

        client.add_records.assert_called_once()
        assert registry.list_pending() == []

    async def test_identical_salesforce_update_records_reissue_collects_the_decision(
        self, monkeypatch, audit_dir,
    ):
        registry = self._registry(monkeypatch)
        client = MagicMock()
        client.describe_fields.return_value = [
            SalesforceField("Id", "Record ID", "id", False, False, False, False),
            SalesforceField("Phone", "Phone", "phone", True, True, True, False),
        ]
        id_a, id_b = "001000000000001AAA", "001000000000002AAA"
        rows = [{"Id": id_a, "Phone": "1"}, {"Id": id_b, "Phone": "2"}]
        client.find_records.side_effect = [rows, list(reversed(rows))]
        connector = SalesforceConnector(client)
        dispatcher = McpDispatcher(lambda: {"salesforce": connector})
        args = {
            "object_type": "Account",
            "records": json.dumps([{"Id": id_a, "Phone": "10"}, {"Id": id_b, "Phone": "20"}]),
            "reason": "r",
        }

        first = await dispatcher.call("s1", "salesforce", "salesforce_update_records", dict(args))
        assert first["status"] == "approval_pending"
        await self._accept(registry, first)
        await dispatcher.call("s1", "salesforce", "salesforce_update_records", dict(args))

        client.update_records.assert_called_once()
        assert registry.list_pending() == []

    async def test_a_differing_write_does_not_coalesce_onto_a_pending_card(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch, hold_window=5.0)
        connector, _client = self._slack()
        dispatcher = McpDispatcher(lambda: {"slack": connector})

        task_a = asyncio.create_task(self._send(dispatcher, "a"))
        assert await wait_until_async(lambda: len(registry.list_pending()) == 1, timeout=2.0)
        registry.hold_window = 0
        result_b = await self._send(dispatcher, "b")

        assert result_b["status"] == "approval_pending"
        assert len(registry.list_pending()) == 2
        for card in registry.list_pending():
            registry.answer(card.id, "deny")
        await asyncio.gather(task_a, return_exceptions=True)

    async def test_read_replay_requires_identical_released_content(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch)
        kwargs = base_kwargs(gate="review", tool="slack_read_channel", connector="slack", details_text="one")
        scope = {"channel_id": "C1", "limit": 1}

        with gate.request_args_scope(scope):
            first = await gated_call_or_pending(**kwargs)
        assert first["status"] == "approval_pending"
        await self._accept(registry, first)

        with gate.request_args_scope(scope):
            assert await gated_call_or_pending(**kwargs) is FILTERED
        assert registry.list_pending() == []

        with gate.request_args_scope({"channel_id": "C1", "limit": 500}):
            wider = await gated_call_or_pending(**kwargs)
        assert wider["status"] == "approval_pending"

        iban = dict(kwargs, details_text="one\ntwo IBAN HU42117730161111101800000000")
        with gate.request_args_scope(scope):
            changed = await gated_call_or_pending(**iban)
        assert changed["status"] == "approval_pending"
        assert registry.get(changed["approval_id"]).pii_forces_confirmation
        for result in (wider, changed):
            registry.answer(result["approval_id"], "deny")

    async def test_coalescing_with_real_args(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch, hold_window=5.0)
        kwargs = base_kwargs(gate="review", tool="gmail_get_message", args={"id": "1"})

        async def _call():
            with gate.request_args_scope({"id": "1"}):
                return await gate.gated_call(**kwargs)

        async def _decide_once_pending():
            assert await wait_until_async(lambda: len(registry.list_pending()) >= 1, timeout=2.0)
            await asyncio.sleep(0.05)
            pending = registry.list_pending()
            assert len(pending) == 1  # one card for two identical requests
            registry.answer(pending[0].id, "accept")

        (a, b), _ = await asyncio.gather(
            asyncio.gather(_call(), _call()), _decide_once_pending(),
        )

        assert a is FILTERED and b is FILTERED


class TestPendingApprovalCarriesPreview:
    """The ``preview`` dict gated_call()
    hands to show_popup()/show_read_popup() is now also stamped onto the
    PendingApproval itself, at registration time -- before any
    _popup_executor worker has ever run build_card_html for it. A future
    consumer (the binder's own read-only fragment endpoint) can disclose
    from it without waiting on that worker -- see approvals.PendingApproval.
    preview's own docstring, and test_approvals.py's own registry-level
    tests for the "known before html" ordering itself (deterministic there;
    racy to observe through a real, unsaturated _popup_executor, which is
    why this class doesn't try)."""

    async def test_review_gate_stamps_the_preview_dict_at_registration(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        task = asyncio.create_task(gated_call_or_pending(**base_kwargs(
            gate="review", preview={"from": "alice@example.com", "subject": "Q3 plan"},
        )))
        try:
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)
            approval = registry.list_pending()[0]
            assert approval.preview == {"from": "alice@example.com", "subject": "Q3 plan"}
        finally:
            # Always release the still-blocked worker, even if an assertion
            # above failed -- otherwise it's stuck on card.event.wait()
            # forever and the test process never exits.
            for pending in registry.list_pending():
                registry.answer(pending.id, "deny")
            with contextlib.suppress(RuntimeError):
                await task

    async def test_popup_gate_stamps_the_preview_dict_too(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        task = asyncio.create_task(gated_call_or_pending(**base_kwargs(
            gate="popup", tool="gmail_create_draft", preview={"to": "bob@example.com"},
        )))
        try:
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)
            approval = registry.list_pending()[0]
            assert approval.preview == {"to": "bob@example.com"}
        finally:
            for pending in registry.list_pending():
                registry.answer(pending.id, "deny")
            with contextlib.suppress(RuntimeError):
                await task

    async def test_no_preview_given_stamps_an_empty_dict_not_none(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        task = asyncio.create_task(gated_call_or_pending(**base_kwargs(gate="review", preview=None)))
        try:
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)
            approval = registry.list_pending()[0]
            assert approval.preview == {}
        finally:
            for pending in registry.list_pending():
                registry.answer(pending.id, "deny")
            with contextlib.suppress(RuntimeError):
                await task

    async def test_stamped_preview_never_carries_details_text_or_body_content(self, monkeypatch, audit_dir):
        # Preview dicts carry metadata only, never body or content.
        # gated_call() never merges details_text/raw content into preview
        # before it reaches register_or_coalesce -- assert that directly
        # against gate.py's own call sites, not just against whatever a
        # particular test happens to pass in.
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        preview = {"from": "alice@example.com"}
        task = asyncio.create_task(gated_call_or_pending(**base_kwargs(
            gate="review", preview=preview, details_text="the full message body, never in preview",
        )))
        try:
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)
            approval = registry.list_pending()[0]
            assert approval.preview == preview
            assert "the full message body" not in json.dumps(approval.preview)
        finally:
            for pending in registry.list_pending():
                registry.answer(pending.id, "deny")
            with contextlib.suppress(RuntimeError):
                await task


class TestManyPendingApprovalsAreAllReviewable:
    """The popup executor must hold at least as many workers as the
    registry can have approvals live at once, or an approval past its worker
    count never gets its card HTML built at all -- a placeholder page alone
    doesn't remove that stall (see gate.py's own _popup_executor comment)."""

    async def test_past_the_old_literal_eight_every_approval_still_gets_rendered(self, monkeypatch, audit_dir):
        from concurrent.futures import ThreadPoolExecutor

        n = 20  # past the old literal-8 worker count; approvals.DEFAULT_MAX_PENDING_PER_PRINCIPAL
        registry = PendingApprovalRegistry(
            # Deliberately NOT this file's usual hold_window=5.0/pending_ttl=5.0:
            # those are fine for a test that registers one approval, and
            # actively wrong for the only test that needs n of them alive at
            # the same instant.
            #
            # pending_ttl bounds how long an approval may sit un-answered,
            # and gated_call_or_pending() sweeps every lapsed one (_pop_registry_
            # expirations -> pop_expired_events, which finalizes them as
            # "expired" and sets their UI-step event, so they leave
            # list_pending()). That sweep runs *partway through* gated_call,
            # after its asyncio.to_thread PII/audit hops -- so on a runner
            # slow enough that the n calls stagger over more than pending_ttl,
            # the last ones to arrive expire the first ones' approvals before
            # the set is ever complete, and "n pending at once" stops being
            # reachable at all rather than merely being slow. Observed
            # directly: 14 of 20 swept at t+14s, leaving 6 pending forever.
            # 300s is simply longer than this test can take; production's own
            # default is 15 minutes.
            #
            # hold_window is the other half: every call returns its
            # "approval_pending" result promptly and the approval stays live
            # for _drive_interaction to render. Nothing here is testing the
            # hold window. (It once also starved the default to_thread pool
            # -- wait_async() parked a worker per held call -- see
            # test_gate_latency.py for the guard against that coming back.)
            hold_window=0.05, pending_ttl=300.0, ledger_ttl=300.0,
            max_pending=n, max_pending_per_principal=n,
        )
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        # Sized to the registry's own max_pending -- exactly the
        # relationship daemon_main.py's configure_popup_executor() call
        # establishes for the real executor -- so this proves the sizing
        # relationship itself, not just that a bigger pool happens to work.
        # (monkeypatch restores gate._popup_executor to whatever it was
        # before this test regardless of how the test exits.)
        test_executor = ThreadPoolExecutor(max_workers=registry.max_pending, thread_name_prefix="pf-popup-test")
        monkeypatch.setattr(gate, "_popup_executor", test_executor)

        tasks = [
            asyncio.create_task(gated_call_or_pending(**base_kwargs(gate="review", tool=f"gmail_get_message_{i}")))
            for i in range(n)
        ]
        try:
            # 10s each, not more: the whole test runs in ~0.2s, and the
            # two budgets together have to leave pyproject.toml's global
            # 30s pytest-timeout enough room to still report a *failed
            # assertion* rather than a SIGALRM landing mid-cleanup -- an
            # interrupted cleanup is how this test would leak the very
            # blocked worker thread it exists to reason about.
            assert await wait_until_async(lambda: len(registry.list_pending()) == n, timeout=10.0)
            # The actual regression: every one of these must have real card
            # HTML, not merely be registered and listed -- a worker-starved
            # approval sits at html == "" forever.
            assert await wait_until_async(lambda: all(a.html for a in registry.list_pending()), timeout=10.0)
        finally:
            # Order matters. Awaiting the gated_call tasks first is what
            # makes the deny below exhaustive: an approval is registered
            # from inside gated_call, so once every one of these has
            # returned, no further approval can appear -- whereas a single
            # deny-the-current-snapshot pass taken while they were still
            # arriving would miss whichever registered a moment later,
            # leaving its _run_in_popup_executor worker blocked on
            # card.event.wait() forever: a leaked non-daemon thread the
            # whole process hangs on at interpreter shutdown, long after
            # pytest has printed its result. They return promptly whatever
            # the asserts above did, because hold_window is ~0.
            await asyncio.gather(*tasks, return_exceptions=True)
            # Every worker still blocked is blocked on a card whose event is
            # unset, which is exactly what list_pending() returns -- so this
            # releases all of them, and none of the confirm-dialog follow-ups
            # that could register something new is reachable from "deny".
            for approval in registry.list_pending():
                registry.answer(approval.id, "deny")
            # wait=True rather than the usual fire-and-forget: it turns a
            # leaked worker into an ordinary test failure (a hang the global
            # pytest-timeout ends, here, with a traceback) instead of a
            # clean-looking run that wedges at interpreter exit.
            test_executor.shutdown(wait=True)


class TestDeferredApprovalProtocol:
    """A call that doesn't get a human decision within the registry's hold
    window returns a structured
    "approval_pending" result instead of continuing to block; a later,
    identical call finds the decision in the ledger and releases without a
    second prompt."""

    async def test_hold_window_elapsing_returns_pending_instead_of_blocking(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        # show_read_popup is deliberately left un-mocked here: the real
        # WebApprovalUI-backed implementation genuinely blocks on a
        # threading.Event until answered, and nothing in this test ever
        # answers it -- so this reliably stays pending past the hold window,
        # unlike a synchronous mock racing the clock.

        # Raised, never returned: a caller that awaits gated_call for the
        # gate alone must not carry on and act (ADR 0093).
        with pytest.raises(ApprovalPending) as raised:
            await gate.gated_call(**base_kwargs(gate="review"))
        result = raised.value.result

        assert result["status"] == "approval_pending"
        assert result["approval_id"]
        assert "message" in result

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approval_pending"

        # Clean up the still-running background interaction.
        pending = registry.get(result["approval_id"])
        registry.answer(pending.id, "deny")
        await asyncio.sleep(0.02)

    async def test_pending_result_carries_the_configured_base_url(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        registry.set_base_url("http://localhost:8765")
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        result = await gated_call_or_pending(**base_kwargs(gate="review"))

        assert result["url"] == f"http://localhost:8765/approvals/{result['approval_id']}"
        registry.answer(registry.get(result["approval_id"]).id, "deny")
        await asyncio.sleep(0.02)

    async def test_reissued_identical_call_releases_from_the_ledger_without_a_second_popup(
        self, monkeypatch, audit_dir,
    ):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first = await gated_call_or_pending(**base_kwargs(gate="review"))
        assert first["status"] == "approval_pending"

        approval = registry.get(first["approval_id"])
        registry.answer(approval.id, "accept")
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)
        assert approval.final_decision == "accept"

        second = await gated_call_or_pending(**base_kwargs(gate="review"))

        assert second is FILTERED
        entries = read_audit_entries(audit_dir)
        decisions = [e["decision"] for e in entries]
        assert decisions == ["approval_pending", "approved"]
        # The release entry's decided_at is the human's real click, distinct
        # from this entry's own (later) write time.
        assert entries[1]["decided_at"]

    async def test_reissued_call_after_a_binder_decision_audits_with_the_batch_id(self, monkeypatch, audit_dir):
        # A decision released through
        # answer_batch()'s decided_via/batch_id stamping (approvals.py)
        # survives finalize() -> consume_ledger() -> LedgerHit ->
        # gate.py's own audit() closure, all the way into the audit entry
        # that actually releases the re-issued call -- see gate.py's
        # module docstring.
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first = await gated_call_or_pending(**base_kwargs(gate="review"))
        assert first["status"] == "approval_pending"

        approval = registry.get(first["approval_id"])
        assert registry.answer(approval.id, "accept", decided_via="binder", batch_id="batch-123") is True
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)

        second = await gated_call_or_pending(**base_kwargs(gate="review"))

        assert second is FILTERED
        entries = read_audit_entries(audit_dir)
        decisions = [e["decision"] for e in entries]
        assert decisions == ["approval_pending", "approved"]
        assert entries[1]["decided_via"] == "binder"
        assert entries[1]["batch_id"] == "batch-123"
        # The pending entry never carries binder provenance -- there was
        # no decision yet when it was written.
        assert entries[0]["decided_via"] == ""
        assert entries[0]["batch_id"] == ""

    async def test_write_gate_ledger_entry_is_single_use(self, monkeypatch, audit_dir):
        # Read decisions stay reusable within the ledger TTL; write
        # decisions don't -- a second identical write must re-gate, not
        # silently replay the first's approval (ADR 0073).
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first = await gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft"))
        assert first["status"] == "approval_pending"
        approval = registry.get(first["approval_id"])
        registry.answer(approval.id, "accept")
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)

        second = await gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft"))
        assert second is FILTERED  # ledger hit, no popup

        third = await gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft"))
        assert third["status"] == "approval_pending"  # ledger already consumed -- re-gates

        # Clean up the third call's own still-running background interaction.
        registry.answer(registry.get(third["approval_id"]).id, "deny")
        await asyncio.sleep(0.02)

    async def _decide_first_pending(self, registry, decision, *, exclude=()):
        """Answer the first pending card whose id is not in ``exclude``, once
        one appears, and return its id."""
        assert await wait_until_async(
            lambda: any(a.id not in exclude for a in registry.list_pending()), timeout=2.0,
        )
        [card] = [a for a in registry.list_pending() if a.id not in exclude]
        registry.answer(card.id, decision)
        return card.id

    async def test_write_decided_within_the_hold_window_is_single_use(self, monkeypatch, audit_dir):
        # The decision reaches the original call directly, not through the
        # ledger; an identical write afterwards must still go back through
        # the gate instead of replaying it (ADR 0073).
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        kwargs = base_kwargs(gate="popup", tool="gmail_create_draft")

        first, first_id = await asyncio.gather(
            gated_call_or_pending(**kwargs), self._decide_first_pending(registry, "accept"),
        )
        assert first is FILTERED

        # A new card, not a replay: deny it, and the call is denied.
        with pytest.raises(gate.GateDeniedError):
            await asyncio.gather(
                gated_call_or_pending(**kwargs),
                self._decide_first_pending(registry, "deny", exclude={first_id}),
            )

        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert decisions == ["approved", "rejected"]

    async def test_write_decided_within_the_hold_window_leaves_no_expired_row(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=0.05)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first, _ = await asyncio.gather(
            gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft")),
            self._decide_first_pending(registry, "accept"),
        )
        assert first is FILTERED

        await asyncio.sleep(0.1)  # past the ledger TTL
        gate._pop_registry_expirations(registry)

        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert decisions == ["approved"]

    async def test_read_decided_within_the_hold_window_leaves_no_expired_row(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=0.05)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first, _ = await asyncio.gather(
            gated_call_or_pending(**base_kwargs(gate="review")), self._decide_first_pending(registry, "accept"),
        )
        assert first is FILTERED

        await asyncio.sleep(0.1)  # past the ledger TTL
        gate._pop_registry_expirations(registry)

        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert decisions == ["approved"]

    async def test_replayed_read_leaves_no_expired_row_after_the_ledger_ttl(self, monkeypatch, audit_dir):
        # A read released from the ledger was released: its lapse is not
        # "expired", which means nothing was released (ADR 0073).
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first = await gated_call_or_pending(**base_kwargs(gate="review"))
        assert first["status"] == "approval_pending"
        approval = registry.get(first["approval_id"])
        registry.answer(approval.id, "accept")
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)

        assert await gated_call_or_pending(**base_kwargs(gate="review")) is FILTERED
        assert await gated_call_or_pending(**base_kwargs(gate="review")) is FILTERED  # replays

        approval.ledger_expires_at = 0.0  # the ledger TTL lapses
        gate._pop_registry_expirations(registry)

        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert decisions == ["approval_pending", "approved", "approved"]
        assert registry.get(approval.id) is None  # still cleaned up

    async def test_uncollected_decision_is_still_audited_as_expired(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first = await gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft"))
        assert first["status"] == "approval_pending"
        approval = registry.get(first["approval_id"])
        registry.answer(approval.id, "accept")
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)

        approval.ledger_expires_at = 0.0  # nobody came back for it
        gate._pop_registry_expirations(registry)

        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert decisions == ["approval_pending", "expired"]

    async def test_concurrent_identical_write_is_refused_while_the_first_waits(self, monkeypatch, audit_dir):
        # One decision never releases two writes: the second identical call,
        # issued while the first is still waiting on its card, is refused
        # and releases nothing; the first gets the decision (ADR 0073).
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        kwargs = base_kwargs(gate="popup", tool="gmail_create_draft")

        first = asyncio.create_task(gated_call_or_pending(**kwargs))
        assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)

        with pytest.raises(IdenticalWriteAwaitingApprovalError, match="already awaiting approval"):
            await gated_call_or_pending(**kwargs)
        assert len(registry.list_pending()) == 1  # no second card either

        registry.answer(registry.list_pending()[0].id, "accept")
        assert await first is FILTERED

        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert sorted(decisions) == ["approved", "error"]  # the refusal, then the one release
        assert decisions.count("approved") == 1

    async def test_reissued_write_after_pending_still_collects_its_decision(self, monkeypatch, audit_dir):
        # Coalescing a write onto an approval nobody waits on is how a
        # deferred write collects its decision, so it must keep working.
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        kwargs = base_kwargs(gate="popup", tool="gmail_create_draft")

        first = await gated_call_or_pending(**kwargs)
        assert first["status"] == "approval_pending"
        registry.hold_window = 5.0

        second, _ = await asyncio.gather(
            gated_call_or_pending(**kwargs), self._decide_first_pending(registry, "accept"),
        )
        assert second is FILTERED

        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert decisions == ["approval_pending", "approved"]
        assert registry.get(first["approval_id"]) is None  # consumed on collection


class TestPrincipalScopedLedger:
    """A released read stays on the ledger for a re-issue, but only for the principal it was
    decided for."""

    async def test_another_principals_identical_read_gets_its_own_card(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        with principal_scope(Principal(id="alice")):
            first = await gated_call_or_pending(**base_kwargs(gate="review"))
            assert first["status"] == "approval_pending"
            approval = registry.get(first["approval_id"])
            registry.answer(approval.id, "accept")
            assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)
            assert await gated_call_or_pending(**base_kwargs(gate="review")) is FILTERED

        with principal_scope(Principal(id="bob")):
            bobs = await gated_call_or_pending(**base_kwargs(gate="review"))
        assert bobs["status"] == "approval_pending"
        assert bobs["approval_id"] != first["approval_id"]

        registry.answer(registry.get(bobs["approval_id"]).id, "deny")
        await asyncio.sleep(0.02)


CORP = SimpleNamespace(sender="a@corp.example", labels=[])


def _org_row(value: str = "corp.example", scope: str = "gmail.sender_domain", verbs=(Verb.READ,)):
    ops = scope_rows.implied_operations(scope, verbs)
    return scope_rows.ScopeRow(
        id=scope_rows.row_id_for(scope, [value]), scope=scope, value=[value],
        verbs=frozenset(verbs), operations=ops,
    )


def _corp_ctx() -> ReviewContext:
    return ReviewContext(connector="gmail", tool="gmail_get_message", args={}, raw_data=CORP, my_email="")


class TestOrgRules:
    """Organization rules (issue 1167): checked after the person's own rules for an unscoped call,
    attributed as ``org_rule``, and re-evaluated for every principal's pending card on a change."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch):
        auto_accept.set_policy_v2_store_rules([])
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        approval_ui.init_approval_ui(WebApprovalUI())
        yield
        auto_accept.set_policy_v2_store_rules([])
        org_rules.reset()

    @staticmethod
    def _person_rows(*rows):
        auto_accept.set_policy_v2_store_rules(scope_rows.compile_rows(list(rows)))

    @staticmethod
    def _denying_popups(monkeypatch):
        shown: list = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (shown.append(1) or "deny", None))
        return shown

    async def test_an_org_rule_auto_accepts_an_unscoped_call_and_is_attributed(self, audit_dir):
        row = _org_row()
        org_rules.set([row])

        assert await gate.gated_call(**base_kwargs(raw_data=CORP)) is FILTERED

        [entry] = read_audit_entries(audit_dir)
        assert (entry["decision"], entry["allowed_by"], entry["rule_id"]) == ("auto_accepted", "org_rule", row.id)

    async def test_a_person_rule_with_the_same_scope_and_value_wins(self, audit_dir):
        row = _org_row()
        org_rules.set([row])
        self._person_rows(row)

        assert await gate.gated_call(**base_kwargs(raw_data=CORP)) is FILTERED

        [entry] = read_audit_entries(audit_dir)
        assert (entry["allowed_by"], entry["rule_id"]) == ("person_rule", row.id)

    async def test_a_scoped_call_without_a_token_rule_ignores_the_org_rule(self, monkeypatch, audit_dir):
        org_rules.set([_org_row()])
        self._denying_popups(monkeypatch)

        with scoped_tokens.token_scope(_scoped_token(rules=())):
            with pytest.raises(gate.GateDeniedError):
                await gate.gated_call(**base_kwargs(raw_data=CORP))

        assert all(e["decision"] != "auto_accepted" for e in read_audit_entries(audit_dir))

    async def test_an_unattended_call_covered_by_an_org_rule_is_auto_accepted(self, audit_dir):
        org_rules.set([_org_row()])

        with gate.unattended_scope(True):
            assert await gate.gated_call(**base_kwargs(raw_data=CORP)) is FILTERED

        [entry] = read_audit_entries(audit_dir)
        assert (entry["decision"], entry["allowed_by"]) == ("auto_accepted", "org_rule")

    def test_a_token_only_predicate_row_in_the_admin_config_is_not_matched(self):
        custom = scope_rows.ScopeRow(
            id="c1", scope=None, value=["x"], verbs=frozenset({Verb.READ}),
            operations=frozenset({"gmail.read_message"}), predicate="upstream.approved_tool",
        )
        org_rules.load_from_config({"org_rules": [scope_rows.row_to_dict(custom)]})

        assert gate._evaluate_auto_accept("gmail.read_message", _corp_ctx())[0] is False
        assert gate._rules_in_scope(None) == []

    def test_a_token_only_org_rule_is_filtered_out_of_the_gate_lists(self, monkeypatch):
        rule = PolicyRule(
            id="r-up", predicate="upstream.approved_tool", value=None, operations=frozenset({"gmail.read_message"}),
        )
        monkeypatch.setattr(org_rules, "rules", lambda: [rule])

        assert gate._rules_in_scope(None) == []
        assert gate._evaluate_auto_accept("gmail.read_message", _corp_ctx())[0] is False

    async def test_the_org_list_changing_between_two_calls_changes_the_next_source_only(self, audit_dir):
        row = _org_row()
        self._person_rows(row)
        org_rules.set([row])
        await gate.gated_call(**base_kwargs(raw_data=CORP))

        auto_accept.set_policy_v2_store_rules([])
        await gate.gated_call(**base_kwargs(raw_data=CORP))

        sources = [e["allowed_by"] for e in read_audit_entries(audit_dir)]
        assert sources == ["person_rule", "org_rule"]

    async def test_the_temp_accept_window_audits_as_person(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("accept", None))
        sheets_args = {"spreadsheet_id": "sheet-1", "range_a1": "A1:B2", "values": [["x"]]}
        kwargs = base_kwargs(gate="popup", connector="drive", tool="drive_sheets_write_range", args=sheets_args)
        org_rules.set([_org_row()])  # present but covering nothing here

        await gate.gated_call(**kwargs)
        await gate.gated_call(**kwargs)

        window = [
            e for e in read_audit_entries(audit_dir)
            if e["auto_accept_rule"] == "session_temp_accept" and e["decision"] == "auto_accepted"
        ]
        assert [e["allowed_by"] for e in window] == ["person"]

    async def test_pii_still_forces_the_card_despite_an_org_rule(self, monkeypatch, audit_dir):
        org_rules.set([_org_row()])
        shown = self._denying_popups(monkeypatch)

        with pytest.raises(RuntimeError):
            await gate.gated_call(**base_kwargs(
                raw_data=CORP, details_text="Wire it to DE89370400440532013000, thanks.",
            ))

        assert shown == [1]
        assert all(e["decision"] != "auto_accepted" for e in read_audit_entries(audit_dir))

    def test_a_tag_writing_operation_is_not_covered(self):
        op = "drive.set_file_tags"
        row = scope_rows.ScopeRow(
            id="r-tag", scope="gmail.sender_domain", value=["corp.example"], verbs=frozenset({Verb.READ}),
            operations=frozenset({op}),
        )
        org_rules.set([row])

        assert gate._evaluate_auto_accept(op, _corp_ctx())[0] is False

    def test_rule_values_include_an_org_rules_values(self):
        org_rules.set([_org_row("corp.example")])
        self._person_rows(_org_row("mine.example"))

        assert gate.rule_values("trusted_sender_domain", "gmail.read_message") == ["mine.example", "corp.example"]

    def test_preflight_returns_the_source(self):
        row = _org_row("dash", scope="peek.page", verbs=(Verb.ADD,))
        org_rules.set([row])
        args = {"slug": "dash"}

        assert gate.preflight_auto_accept("peek.upload_page", args)[0::4] == ("auto_accept", "organization")
        self._person_rows(row)
        assert gate.preflight_auto_accept("peek.upload_page", args)[0::4] == ("auto_accept", "person")
        org_rules.set([])
        auto_accept.set_policy_v2_store_rules([])
        assert gate.preflight_auto_accept("peek.upload_page", args)[0::4] == ("requires_review", "")

    async def test_propose_policy_change_refuses_an_org_rule_id(self, tmp_path):
        config = tmp_path / "settings.yaml"
        config.write_text("auto_accept: {}\n", encoding="utf-8")
        auto_accept.init_config_path(str(config))
        row = _org_row()
        org_rules.set([row])

        for operation in ("remove", "update"):
            with pytest.raises(ValueError) as err:
                await gate.propose_policy_change(operation=operation, reason="r", rule_id=row.id)
            assert str(err.value) == (
                "That rule is set by your organization; only an administrator can change it on the Admin page."
            )

    async def test_an_org_rule_change_resolves_only_the_pending_card_it_covers(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))

        cards = {}
        for name, sender in (("alice", "a@other.example"), ("bob", "b@corp.example")):
            with principal_scope(Principal(id=name)):
                result = await gated_call_or_pending(
                    **base_kwargs(gate="review", raw_data=SimpleNamespace(sender=sender, labels=[])),
                )
            assert result["status"] == "approval_pending"
            cards[name] = registry.get(result["approval_id"])
        assert not any(c.is_finalized() for c in cards.values())

        org_rules.set([_org_row("corp.example")])
        org_rules.notify_changed()

        assert cards["bob"].final_decision == "auto_accepted"
        assert cards["bob"].final_rule_source == "organization"
        assert not cards["alice"].is_finalized()

        with principal_scope(Principal(id="bob")):
            retry = await gated_call_or_pending(
                **base_kwargs(gate="review", raw_data=SimpleNamespace(sender="b@corp.example", labels=[])),
            )
        assert retry is FILTERED
        with principal_scope(Principal(id="bob")):
            late = read_audit_entries(get_audit_logger()._log_dir)[-1]  # bob's own log
        assert late["decision"] == "auto_accepted"
        assert late["allowed_by"] == "org_rule"
        assert late["rule_id"] == _org_row("corp.example").id

        registry.answer(cards["alice"].id, "deny")
        await asyncio.sleep(0.02)


class TestRulesChangedReevaluation:
    """A rule change resolves the pending cards the new rules cover (gate._on_rules_changed ->
    PendingApprovalRegistry.reevaluate_all), through gate._should_auto_accept."""

    def _registry(self, monkeypatch, evaluator):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", evaluator)
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        return registry

    async def _resolves_on_rule_change(self, monkeypatch, audit_dir, gate_kind, **overrides):
        registry = self._registry(monkeypatch, FakeEvaluator())
        kwargs = base_kwargs(gate=gate_kind, **overrides)

        first = await gated_call_or_pending(**kwargs)
        assert first["status"] == "approval_pending"
        approval = registry.get(first["approval_id"])

        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((False, "")))
        auto_accept.notify_rules_changed()
        assert not approval.is_finalized()

        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "new_rule")))
        auto_accept.notify_rules_changed()
        assert approval.final_decision == "auto_accepted"

        assert await gated_call_or_pending(**kwargs) is FILTERED
        decisions = [e["decision"] for e in read_audit_entries(audit_dir)]
        assert decisions[-1] == "auto_accepted"
        return registry

    async def _a_held_call_released_by_a_rule_change(self, monkeypatch, audit_dir, gate_kind, **overrides):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        held = asyncio.ensure_future(gated_call_or_pending(**base_kwargs(gate=gate_kind, **overrides)))
        for _ in range(200):
            if registry._pending:
                break
            await asyncio.sleep(0.01)
        assert registry._pending and not held.done()

        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "new_rule")))
        auto_accept.notify_rules_changed()
        assert await asyncio.wait_for(held, timeout=5) is FILTERED
        late = read_audit_entries(audit_dir)[-1]
        assert late["decision"] == "auto_accepted"
        assert late["auto_accept_rule"] == "new_rule"

    async def test_a_held_review_call_is_released_when_a_rule_change_covers_it(self, monkeypatch, audit_dir):
        await self._a_held_call_released_by_a_rule_change(monkeypatch, audit_dir, "review")

    async def test_a_held_popup_call_is_released_when_a_rule_change_covers_it(self, monkeypatch, audit_dir):
        await self._a_held_call_released_by_a_rule_change(
            monkeypatch, audit_dir, "popup", tool="gmail_create_draft",
        )

    async def test_rules_change_resolves_only_cards_the_new_rules_cover(self, monkeypatch, audit_dir):
        await self._resolves_on_rule_change(monkeypatch, audit_dir, "review")

    async def test_rules_change_resolves_a_pending_popup_card(self, monkeypatch, audit_dir):
        await self._resolves_on_rule_change(monkeypatch, audit_dir, "popup", tool="gmail_create_draft")

    async def test_a_rule_change_by_one_principal_leaves_another_principals_card_pending(
        self, monkeypatch, audit_dir,
    ):
        def only_alice(operation_key, ctx):
            ok = current_principal().id == "alice"
            return (ok, "alice_rule" if ok else "", "alice_rule" if ok else "", "person" if ok else "")

        registry = self._registry(monkeypatch, FakeEvaluator())
        cards = {}
        for name in ("alice", "bob"):
            with principal_scope(Principal(id=name)):
                result = await gated_call_or_pending(**base_kwargs(gate="review"))
            assert result["status"] == "approval_pending"
            cards[name] = registry.get(result["approval_id"])

        monkeypatch.setattr(gate, "_evaluate_auto_accept", only_alice)
        with principal_scope(Principal(id="alice")):
            auto_accept.notify_rules_changed()

        assert cards["alice"].final_decision == "auto_accepted"
        assert not cards["bob"].is_finalized()

        registry.answer(cards["bob"].id, "deny")
        await asyncio.sleep(0.02)


class TestAdaptiveHoldWindow:
    """Without an adaptive hold window, a sequential agent never
    fills the binder -- it stalls the full hold_window on call #1, relays
    that one link, and only issues call #2 once a human has already
    answered. Once this principal has one unfinalized approval outstanding,
    a later, distinct gated call collapses its own wait to zero instead of
    blocking the full window too."""

    async def test_second_distinct_call_returns_pending_immediately(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first_task = asyncio.create_task(
            gated_call_or_pending(**base_kwargs(gate="review", tool="gmail_get_message_1"))
        )
        try:
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)

            started = time.monotonic()
            second = await gated_call_or_pending(**base_kwargs(gate="review", tool="gmail_get_message_2"))
            elapsed = time.monotonic() - started

            assert second["status"] == "approval_pending"
            # Nowhere near hold_window=5.0 -- proves the wait actually
            # collapsed rather than merely returning to check twice as fast.
            assert elapsed < 1.0
        finally:
            for pending in registry.list_pending():
                registry.answer(pending.id, "deny")
            with contextlib.suppress(RuntimeError):
                await first_task

    async def test_first_call_alone_still_holds_and_resolves_inline_when_a_human_is_quick(
        self, monkeypatch, audit_dir,
    ):
        registry = PendingApprovalRegistry(hold_window=2.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        async def _decide_once_pending():
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)
            registry.answer(registry.list_pending()[0].id, "accept")

        result, _ = await asyncio.gather(
            gated_call_or_pending(**base_kwargs(gate="review")), _decide_once_pending(),
        )

        # No other approval was ever pending, so adaptive_hold never
        # applies: the call holds long enough for the quick decision above
        # to land, and returns the real result rather than "pending".
        assert result is FILTERED

    async def test_adaptive_hold_false_keeps_the_full_window_for_a_second_call(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(
            hold_window=0.2, pending_ttl=5.0, ledger_ttl=5.0, adaptive_hold=False,
        )
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first_task = asyncio.create_task(
            gated_call_or_pending(**base_kwargs(gate="review", tool="gmail_get_message_1"))
        )
        try:
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)

            started = time.monotonic()
            second = await gated_call_or_pending(**base_kwargs(gate="review", tool="gmail_get_message_2"))
            elapsed = time.monotonic() - started

            assert second["status"] == "approval_pending"
            assert elapsed >= 0.2
        finally:
            for pending in registry.list_pending():
                registry.answer(pending.id, "deny")
            with contextlib.suppress(RuntimeError):
                await first_task


class TestPendingResultPointsAtTheBinder:
    """_pending_result() carries pending_count and
    binder_url, and the message asks Claude to batch outstanding approvals
    through privacyfence_await_approval instead of relaying one link at a
    time -- but only once there's actually more than one to batch."""

    async def test_solo_pending_result_carries_a_count_of_one_and_the_original_message(
        self, monkeypatch, audit_dir,
    ):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        registry.set_base_url("http://localhost:8765")
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        result = await gated_call_or_pending(**base_kwargs(gate="review"))

        assert result["pending_count"] == 1
        assert result["binder_url"] == "http://localhost:8765/approvals"
        assert "url so they can" in result["message"]  # unchanged single-approval wording

        registry.answer(registry.get(result["approval_id"]).id, "deny")
        await asyncio.sleep(0.02)

    async def test_batched_pending_result_names_the_binder(self, monkeypatch, audit_dir):
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        registry.set_base_url("http://localhost:8765")
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        first_task = asyncio.create_task(
            gated_call_or_pending(**base_kwargs(gate="review", tool="gmail_get_message_1"))
        )
        try:
            assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)

            second = await gated_call_or_pending(**base_kwargs(gate="review", tool="gmail_get_message_2"))

            assert second["pending_count"] == 2
            assert second["binder_url"] == "http://localhost:8765/approvals"
            assert "http://localhost:8765/approvals" in second["message"]
            assert "privacyfence_await_approval once" in second["message"]
        finally:
            for pending in registry.list_pending():
                registry.answer(pending.id, "deny")
            with contextlib.suppress(RuntimeError):
                await first_task


class TestApprovedObjectTypesNeverPopsUp:
    """Regression/repro for a QA discrepancy that couldn't be resolved from
    the audit log alone: the operator reported seeing a live approval popup
    for a Salesforce Account read (salesforce_get_record), while the audit
    log said "auto_accepted" for that same call -- a genuine contradiction,
    since gated_call's own logic makes the two mutually exclusive: the popup
    functions are never invoked once _evaluate_auto_accept() has already
    returned True with no PII detected. This drives real v2 rules configured
    the way the Salesforce connector's approved_object_types rule is meant
    to be used, args shaped exactly like connectors/salesforce.py::_get_record
    builds them, to lock in that invariant -- if this ever starts failing,
    that's the actual bug; if it keeps passing, a future recurrence of the
    live discrepancy is a config or observation issue (e.g. the popup
    belonged to a different call), not a gate.py bug.
    """

    async def test_approved_object_type_read_never_shows_a_popup(self, monkeypatch, audit_dir):
        install_rules({
            "salesforce.read_record": [{"predicate": "approved_object_types", "value": ["Account"]}],
        })

        def fail_if_called(*a, **k):
            raise AssertionError("show_read_popup must not be called when the object type is auto-accepted")

        monkeypatch.setattr(gate, "show_read_popup", fail_if_called)

        result = await gate.gated_call(**base_kwargs(
            connector="salesforce", tool="salesforce_get_record", gate="review",
            args={"object_type": "Account", "record_id": "001xx0000012345"},
        ))

        assert result is FILTERED
        entries = read_audit_entries(audit_dir)
        assert len(entries) == 1
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["auto_accept_rule"] == policy_store.rule_id_for(
            "approved_object_types", ["Account"], (),
        )

    async def test_object_type_outside_allowlist_still_shows_the_popup(self, monkeypatch, audit_dir):
        # Contrast case: Opportunity isn't in the allowlist, so it must take
        # the normal interactive path -- proving the guard above is actually
        # meaningful (it can be reached) and not vacuously always-skipped.
        install_rules({
            "salesforce.read_record": [{"predicate": "approved_object_types", "value": ["Account"]}],
        })
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        popup_calls = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (popup_calls.append(1) or "accept", None))

        result = await gate.gated_call(**base_kwargs(
            connector="salesforce", tool="salesforce_get_record", gate="review",
            args={"object_type": "Opportunity", "record_id": "006xx"},
        ))

        assert result is FILTERED
        assert popup_calls == [1]
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "approved"


class TestRequestId:
    async def test_decision_entries_carry_a_non_empty_request_id(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))

        await gate.gated_call(**base_kwargs())

        entries = read_audit_entries(audit_dir)
        assert entries[0]["request_id"]

    async def test_each_call_gets_a_distinct_request_id(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))

        await gate.gated_call(**base_kwargs())
        await gate.gated_call(**base_kwargs())

        entries = read_audit_entries(audit_dir)
        assert len(entries) == 2
        assert entries[0]["request_id"] != entries[1]["request_id"]


class TestAuditGapSafety:
    """Regression for a real audit-log gap found during QA: a call that
    visibly ran to completion (real data returned, the user saw and
    completed the approval flow) left zero matching entries in the log.
    gated_call now guarantees a decision entry on every exit path, including
    one triggered by an exception from code nobody expected to fail (e.g. a
    native popup call itself raising) -- see the `finally` block in
    gated_call.
    """

    async def test_unexpected_exception_in_review_gate_still_leaves_an_audit_entry(
        self, monkeypatch, audit_dir
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])

        def boom(*a, **k):
            raise RuntimeError("native popup crashed")

        monkeypatch.setattr(gate, "show_read_popup", boom)

        with pytest.raises(RuntimeError, match="native popup crashed"):
            await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert len(entries) == 1
        assert entries[0]["decision"] == "error"
        assert entries[0]["request_id"]

    async def test_unexpected_exception_in_popup_gate_still_leaves_an_audit_entry(
        self, monkeypatch, audit_dir
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())

        def boom(*a, **k):
            raise RuntimeError("native popup crashed")

        monkeypatch.setattr(gate, "show_popup", boom)

        with pytest.raises(RuntimeError, match="native popup crashed"):
            await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        entries = read_audit_entries(audit_dir)
        assert len(entries) == 1
        assert entries[0]["decision"] == "error"

    async def test_exception_while_persisting_an_accept_all_rule_still_audits(
        self, monkeypatch, audit_dir
    ):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        proposal = make_proposal("i_am_sender", None, "gmail_get_message")
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [proposal])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept_all", 0))
        monkeypatch.setattr(gate, "show_rule_confirmation_popup", lambda description, *, sensitive=False: True)

        def boom(*a, **k):
            raise OSError("rules file write failed")

        monkeypatch.setattr(gate, "add_policy_v2_rules", boom)

        with pytest.raises(OSError, match="rules file write failed"):
            await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert len(entries) == 1
        assert entries[0]["decision"] == "error"

    async def test_normal_decision_paths_are_not_double_audited(self, monkeypatch, audit_dir):
        # The finally-block safety net must not add a second entry on top of
        # a normal decision.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        await gate.gated_call(**base_kwargs(gate="review"))

        assert len(read_audit_entries(audit_dir)) == 1


class TestUnattendedMode:
    """gate.is_unattended()/unattended_scope() back the fail-fast path for
    scheduled/unattended Cowork tasks: web/mcp_dispatch.py's McpDispatcher.
    call() wraps a request in unattended_scope(True) when its session
    called privacyfence_begin_unattended_session(). See docs/TECHNICAL_
    REFERENCE.md's "Scheduled / unattended Cowork tasks" section.

    The one invariant that matters more than any individual branch: this
    must never change what auto-accepts -- only what happens when nothing
    does (denies fast instead of opening a popup nobody will answer).
    """

    @pytest.fixture(autouse=True)
    def _reset_unattended_flag(self):
        # unattended_scope always resets on its own __exit__, but guard
        # against a test raising before reaching that point and leaking the
        # flag into a later, unrelated test.
        token = gate._unattended_ctx.set(False)
        yield
        gate._unattended_ctx.reset(token)

    def test_is_unattended_defaults_false(self):
        assert gate.is_unattended() is False

    def test_unattended_scope_sets_and_resets(self):
        assert gate.is_unattended() is False
        with gate.unattended_scope(True):
            assert gate.is_unattended() is True
        assert gate.is_unattended() is False

    def test_unattended_scope_restores_prior_value_not_just_false(self):
        with gate.unattended_scope(True):
            with gate.unattended_scope(False):
                assert gate.is_unattended() is False
            assert gate.is_unattended() is True

    async def test_review_gate_denies_without_popup_when_unattended(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        called = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (called.append(a) or "accept", None))

        with gate.unattended_scope(True):
            with pytest.raises(RuntimeError, match="unattended session"):
                await gate.gated_call(**base_kwargs(gate="review"))

        assert called == []  # popup never shown
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "denied_unattended"

    async def test_unattended_denial_log_names_the_principal_and_session_ref(self, monkeypatch, audit_dir, caplog):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))
        ref = gate.session_ref("s1")

        with caplog.at_level("WARNING", logger="privacyfence.gate"), gate.unattended_scope(True, ref):
            with pytest.raises(RuntimeError, match="unattended session"):
                await gate.gated_call(**base_kwargs(gate="review"))

        line = next(r.getMessage() for r in caplog.records if "Unattended session: denying" in r.getMessage())
        assert f"session ref {ref}" in line
        assert f"principal {gate.current_principal().id}" in line

    async def test_popup_gate_denies_without_popup_when_unattended(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        called = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (called.append(a) or "accept", None))

        with gate.unattended_scope(True):
            with pytest.raises(RuntimeError, match="unattended session"):
                await gate.gated_call(**base_kwargs(gate="popup"))

        assert called == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "denied_unattended"

    async def test_matching_rule_still_auto_accepts_silently_even_when_unattended(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        called = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (called.append(a) or "deny", None))

        with gate.unattended_scope(True):
            result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert called == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"

    async def test_matching_temp_accept_still_auto_accepts_on_writes_when_unattended(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "session_temp_accept")))
        called = []
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (called.append(a) or "deny", None))

        with gate.unattended_scope(True):
            result = await gate.gated_call(**base_kwargs(gate="popup"))

        assert result is FILTERED
        assert called == []

    async def test_rule_matched_but_pii_detected_still_denies_unattended(self, monkeypatch, audit_dir):
        # A matching rule alone isn't enough once the PII gate fires -- see
        # gate.py's module docstring on how PII overrides a matching rule.
        # Unattended mode must deny this exactly like the no-match case.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "trusted_sender_domain")))
        called = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (called.append(a) or "accept", None))

        pii_text = "Please wire the deposit to DE89370400440532013000, thanks."
        with gate.unattended_scope(True):
            with pytest.raises(RuntimeError, match="unattended session"):
                await gate.gated_call(**base_kwargs(gate="review", details_text=pii_text))

        assert called == []
        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "denied_unattended"
        assert entries[0]["pii_detected"] is True

    async def test_not_unattended_still_shows_popup_as_before(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        called = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (called.append(a) or "accept", None))

        result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert len(called) == 1


def _token_rows(rules: Sequence[PolicyRule]) -> tuple[scope_rows.ScopeRow, ...]:
    """A token's own copy of ``rules``, each row keeping its rule's id (ADR 0236)."""
    return tuple(row for rule in rules for row in scope_rows.rows_for_rules([rule], rule.id))


def _scoped_token(
    *, rules: Sequence[PolicyRule] | None = None, tools=("gmail_get_message", "gmail_send_message"),
) -> ScopedToken:
    """A token holding its own copy of ``rules`` (``None``: a Gmail read rule with id "r-in")."""
    return ScopedToken(
        id="st-0123456789ab", label="sales-sync", digest="", principal_id="local", principal_email="",
        principal_display_name="", created_at=time.time(), expires_at=time.time() + 90 * 86400,
        tools=frozenset(tools), rules=_token_rows((_gmail_read_rule("r-in"),) if rules is None else rules),
    )


def _gmail_read_rule(rule_id: str, operation: str = "gmail.read_message") -> PolicyRule:
    return PolicyRule(id=rule_id, predicate="gmail.anything", value=None, operations=frozenset({operation}))


class TestRuleValues:
    """``gate.rule_values``: what a connector reads before gating to compute a selector's input."""

    @pytest.fixture(autouse=True)
    def _no_rules(self):
        auto_accept.set_policy_v2_store_rules([])
        yield
        auto_accept.set_policy_v2_store_rules([])

    @staticmethod
    def _rule(rule_id, value, operation="gmail.read_message", predicate="gmail.query"):
        return PolicyRule(id=rule_id, predicate=predicate, value=value, operations=frozenset({operation}))

    def test_returns_values_of_matching_predicate_and_operation(self):
        auto_accept.set_policy_v2_store_rules([
            self._rule("r1", ["in:inbox"]), self._rule("r2", "label:a"),
            self._rule("r3", ["x"], predicate="other"),
        ])
        assert gate.rule_values("gmail.query", "gmail.read_message") == ["in:inbox", "label:a"]

    def test_deduplicates_and_keeps_rule_order(self):
        auto_accept.set_policy_v2_store_rules([
            self._rule("r1", ["b", "a"]), self._rule("r2", ["a", "c"]),
        ])
        assert gate.rule_values("gmail.query", "gmail.read_message") == ["b", "a", "c"]

    def test_under_a_scoped_token_only_the_tokens_rules(self):
        auto_accept.set_policy_v2_store_rules([self._rule("r1", ["mine"]), self._rule("r2", ["theirs"])])
        with scoped_tokens.token_scope(_scoped_token(rules=(self._rule("r1", ["mine"]),))):
            assert gate.rule_values("gmail.query", "gmail.read_message") == ["mine"]

    def test_non_string_and_empty_values_are_ignored(self):
        auto_accept.set_policy_v2_store_rules([
            self._rule("r1", ["", 7, None, "ok"]), self._rule("r2", None), self._rule("r3", 5),
        ])
        assert gate.rule_values("gmail.query", "gmail.read_message") == ["ok"]

    def test_other_operations_are_ignored(self):
        auto_accept.set_policy_v2_store_rules([self._rule("r1", ["q"], operation="gmail.read_thread")])
        assert gate.rule_values("gmail.query", "gmail.read_message") == []


class TestScopedTokenGate:
    """A call made with a scoped token (ADR 0164): only the token's own rules auto-accept, the
    temp-accept window never does, and anything else is denied at once -- never a card, never a
    pending approval. An unscoped call must behave exactly as before."""

    @pytest.fixture(autouse=True)
    def _no_rules(self):
        auto_accept.set_policy_v2_store_rules([])
        yield
        auto_accept.set_policy_v2_store_rules([])

    @staticmethod
    def _popups(monkeypatch, answer: str = "accept") -> list:
        shown: list = []
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: (shown.append("read") or answer, None))
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: (shown.append("write") or answer, None))
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        return shown

    async def test_only_the_tokens_rules_auto_accept(self, monkeypatch, audit_dir):
        auto_accept.set_policy_v2_store_rules([_gmail_read_rule("r-in")])
        shown = self._popups(monkeypatch)

        with scoped_tokens.token_scope(_scoped_token()):
            result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert shown == []
        [entry] = read_audit_entries(audit_dir)
        assert (entry["decision"], entry["rule_id"]) == ("auto_accepted", "r-in")

    class _RecordingStore:
        def __init__(self, *, fail: bool = False) -> None:
            self.fail = fail
            self.denials: list[tuple[ScopedToken, str]] = []

        def note_denial(self, token, tool, now=None):
            if self.fail:
                raise OSError("disk full")
            self.denials.append((token, tool))

    async def test_a_denied_scoped_call_notes_the_tool_on_the_token(self, monkeypatch, audit_dir):
        recorder = self._RecordingStore()
        scoped_tokens.set_store(recorder)
        self._popups(monkeypatch)
        token = _scoped_token(rules=())

        with scoped_tokens.token_scope(token):
            with pytest.raises(gate.GateDeniedError):
                await gate.gated_call(**base_kwargs(gate="review"))

        assert recorder.denials == [(token, "gmail_get_message")]

    async def test_a_refusal_before_the_gate_notes_the_tool_on_the_token(self, audit_dir):
        recorder = self._RecordingStore()
        scoped_tokens.set_store(recorder)
        token = _scoped_token()

        gate.audit_scoped_refusal("gmail", "gmail_send_message", token, "Tool not in scoped token")

        assert recorder.denials == [(token, "gmail_send_message")]

    async def test_a_store_that_cannot_record_leaves_the_denial_unchanged(self, monkeypatch, audit_dir):
        scoped_tokens.set_store(self._RecordingStore(fail=True))
        self._popups(monkeypatch)

        with scoped_tokens.token_scope(_scoped_token(rules=())):
            with pytest.raises(gate.GateDeniedError) as err:
                await gate.gated_call(**base_kwargs(gate="review"))

        assert str(err.value) == "Request denied: this call uses a scoped token, and none of the token's rules covers it."
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_a_revoked_scope_or_a_missing_store_notes_nothing(self, audit_dir):
        gate.audit_scoped_refusal("gmail", "gmail_get_message", _scoped_token(), "no store")
        recorder = self._RecordingStore()
        scoped_tokens.set_store(recorder)
        gate.audit_scoped_refusal("gmail", "gmail_get_message", scoped_tokens.REVOKED_SCOPE, "revoked")
        assert recorder.denials == []

    async def test_a_matching_rule_outside_the_scope_is_denied(self, monkeypatch, audit_dir):
        auto_accept.set_policy_v2_store_rules([_gmail_read_rule("r-out")])
        shown = self._popups(monkeypatch)

        with scoped_tokens.token_scope(_scoped_token(rules=(_gmail_read_rule("r-in", "gmail.read_thread"),))):
            with pytest.raises(gate.GateDeniedError, match="scoped token, and none of the token's rules"):
                await gate.gated_call(**base_kwargs(gate="review"))

        assert shown == []
        [entry] = read_audit_entries(audit_dir)
        assert (entry["decision"], entry["auto_accept_rule"], entry["rule_id"]) == ("denied_scoped_token", "", "")

    async def test_a_global_rule_never_covers_a_scoped_call(self, monkeypatch, audit_dir):
        auto_accept.set_policy_v2_store_rules([_gmail_read_rule("r-global")])
        shown = self._popups(monkeypatch)

        with scoped_tokens.token_scope(_scoped_token(rules=())):
            with pytest.raises(gate.GateDeniedError, match="scoped token, and none of the token's rules"):
                await gate.gated_call(**base_kwargs(gate="review"))
        # Not vacuous: the same call without the token auto-accepts through the global rule.
        assert await gate.gated_call(**base_kwargs(gate="review")) is FILTERED

        assert shown == []
        decisions = [(e["decision"], e["rule_id"]) for e in read_audit_entries(audit_dir)]
        assert decisions == [("denied_scoped_token", ""), ("auto_accepted", "r-global")]

    async def test_deleting_the_global_rule_leaves_the_token_rule_working(self, monkeypatch, audit_dir):
        rule = _gmail_read_rule("r-in")
        auto_accept.set_policy_v2_store_rules([rule])
        token = _scoped_token(rules=(rule,))
        auto_accept.set_policy_v2_store_rules([])
        shown = self._popups(monkeypatch)

        with scoped_tokens.token_scope(token):
            result = await gate.gated_call(**base_kwargs(gate="review"))

        assert result is FILTERED
        assert shown == []
        [entry] = read_audit_entries(audit_dir)
        assert (entry["decision"], entry["rule_id"]) == ("auto_accepted", "r-in")

    @pytest.mark.parametrize("gate_kind", ["review", "popup"])
    async def test_no_card_and_no_pending_for_a_scoped_call(self, monkeypatch, audit_dir, gate_kind):
        registry = PendingApprovalRegistry(hold_window=0.05, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        shown = self._popups(monkeypatch)
        kwargs = base_kwargs(gate=gate_kind)
        if gate_kind == "popup":
            kwargs.update(tool="gmail_send_message", tool_name="Send Gmail message")

        with scoped_tokens.token_scope(_scoped_token(rules=())):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await gate.gated_call(**kwargs)

        assert shown == []
        assert registry.list_pending() == []
        assert [e["decision"] for e in read_audit_entries(audit_dir)] == ["denied_scoped_token"]

    async def test_temp_accept_does_not_apply_under_a_scope(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "is_temp_accepted", lambda *a, **k: True)
        shown = self._popups(monkeypatch)

        with scoped_tokens.token_scope(_scoped_token()):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_send_message"))
        # Not vacuous: the same call without a scope rides the grace window.
        assert await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_send_message")) is FILTERED

        assert shown == []
        decisions = [(e["decision"], e["auto_accept_rule"]) for e in read_audit_entries(audit_dir)]
        assert decisions == [("denied_scoped_token", ""), ("auto_accepted", "session_temp_accept")]

    async def test_pii_on_a_scoped_call_is_denied(self, monkeypatch, audit_dir):
        auto_accept.set_policy_v2_store_rules([_gmail_read_rule("r-in")])
        shown = self._popups(monkeypatch)

        pii_text = "Please wire the deposit to DE89370400440532013000, thanks."
        with scoped_tokens.token_scope(_scoped_token()):
            with pytest.raises(gate.GateDeniedError, match="scoped token"):
                await gate.gated_call(**base_kwargs(gate="review", details_text=pii_text))

        assert shown == []
        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "denied_scoped_token"
        assert entry["pii_detected"] is True

    def test_preflight_reports_only_the_tokens_rules(self, monkeypatch):
        rules = [
            PolicyRule(
                id=rule_id, predicate="apps_script.project", value=[script],
                operations=frozenset({"apps_script.read_content"}),
            )
            for rule_id, script in (("r-in", "script1"), ("r-out", "script2"))
        ]
        auto_accept.set_policy_v2_store_rules(rules)
        monkeypatch.setattr(gate, "is_temp_accepted", lambda *a, **k: False)

        def predict(script: str) -> tuple[str, str]:
            verdict, _rule, rule_id, _reason, _source = gate.preflight_auto_accept(
                "apps_script.read_content", {"script_id": script},
            )
            return verdict, rule_id

        with scoped_tokens.token_scope(_scoped_token(rules=rules[:1])):
            assert predict("script1") == ("auto_accept", "r-in")
            assert predict("script2") == ("requires_review", "")
            monkeypatch.setattr(gate, "is_temp_accepted", lambda *a, **k: True)
            assert predict("script2") == ("requires_review", "")
        assert predict("script2") == ("auto_accept", "session_temp_accept")

    async def test_propose_is_refused_under_a_scope(self, monkeypatch, audit_dir):
        confirmations: list = []
        monkeypatch.setattr(
            gate, "show_rule_confirmation_popup", lambda *a, **k: confirmations.append(a) or True,
        )

        with scoped_tokens.token_scope(_scoped_token()):
            with pytest.raises(gate.GateDeniedError, match="scoped token cannot change"):
                # An unknown rule id would raise ValueError if validation ran first.
                await gate.propose_policy_change(operation="remove", reason="tidy up", rule_id="no-such-rule")

        assert confirmations == []
        [entry] = read_audit_entries(audit_dir)
        assert (entry["decision"], entry["connector"]) == ("denied_scoped_token", "policy")

    async def test_unscoped_calls_are_unchanged(self, monkeypatch, audit_dir):
        auto_accept.set_policy_v2_store_rules([_gmail_read_rule("r-out")])
        shown = self._popups(monkeypatch, answer="deny")

        # Review: any rule auto-accepts an unscoped call.
        assert await gate.gated_call(**base_kwargs(gate="review")) is FILTERED
        # Popup: no rule covers the write, so the person is asked (and here denies).
        with pytest.raises(gate.GateDeniedError, match="Request denied by user"):
            await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_send_message"))

        assert shown == ["write"]
        decisions = [(e["decision"], e["rule_id"]) for e in read_audit_entries(audit_dir)]
        assert decisions == [("auto_accepted", "r-out"), ("rejected", "")]


class TestClaudeReason:
    """The mandatory "reason" ToolSpec param, carried the same way
    is_unattended() is: a contextvar set by web/mcp_dispatch.py's
    McpDispatcher.call(), read internally by gated_call() via
    current_reason() -- no caller passes it as an explicit kwarg."""

    async def test_reason_scope_value_reaches_the_audit_entry(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        with gate.reason_scope("Summarizing the Q3 budget for the user."):
            await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["claude_reason"] == "Summarizing the Q3 budget for the user."

    async def test_no_reason_scope_defaults_to_empty_string(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["claude_reason"] == ""

    async def test_reason_forwarded_to_show_read_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        captured = {}

        def fake_show_read_popup(title, preview, details, accept_all_choices, pii_categories=None, visibility=None, claude_reason="", seen_count=0, content_kind="generic", pdf_bytes=b"", connector="", preview_bytes=b"", preview_mime_type="", new_info=None, preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow"):
            captured["claude_reason"] = claude_reason
            return "accept", None

        monkeypatch.setattr(gate, "show_read_popup", fake_show_read_popup)

        with gate.reason_scope("Checking for calendar conflicts."):
            await gate.gated_call(**base_kwargs(gate="review"))

        assert captured["claude_reason"] == "Checking for calendar conflicts."

    async def test_reason_forwarded_to_show_popup(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        captured = {}

        def fake_show_popup(title, preview, details, temp_accept_eligible=False, claude_reason="", write_content_flags=None, seen_count=0, connector="", accept_all_choices=None, preview_bytes=b"", preview_mime_type="", preview_tables=None, preview_blocks=None, table_only=False, upload_forced=False, layout="narrow", tool=""):
            captured["claude_reason"] = claude_reason
            return "accept", None

        monkeypatch.setattr(gate, "show_popup", fake_show_popup)

        with gate.reason_scope("Sending the confirmation the user asked for."):
            await gate.gated_call(**base_kwargs(gate="popup", tool="gmail_create_draft"))

        assert captured["claude_reason"] == "Sending the confirmation the user asked for."

    async def test_auto_accepted_call_still_records_reason(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))

        with gate.reason_scope("Reading my own sent mail."):
            await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["decision"] == "auto_accepted"
        assert entries[0]["claude_reason"] == "Reading my own sent mail."

    async def test_scope_does_not_leak_to_calls_outside_it(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("accept", None))

        with gate.reason_scope("Only for this one call."):
            pass  # scope already exited before gated_call runs
        await gate.gated_call(**base_kwargs(gate="review"))

        entries = read_audit_entries(audit_dir)
        assert entries[0]["claude_reason"] == ""


class TestDefaultDetails:
    def test_object_with_dict_is_json_dumped(self):
        class Obj:
            def __init__(self):
                self.sender = "alice@example.com"
                self.subject = "hi"

        out = gate._default_details(Obj())
        assert json.loads(out) == {"sender": "alice@example.com", "subject": "hi"}

    def test_plain_dict_is_json_dumped(self):
        out = gate._default_details({"a": 1, "b": [1, 2]})
        assert json.loads(out) == {"a": 1, "b": [1, 2]}

    def test_unserializable_falls_back_to_str(self):
        # json.dumps(..., default=str) succeeds for almost anything, so to
        # exercise the except-path we need attribute access itself to raise.
        class Weird:
            def __getattribute__(self, item):
                if item == "__dict__":
                    raise RuntimeError("boom")
                return object.__getattribute__(self, item)

            def __str__(self):
                return "weird-fallback"

        out = gate._default_details(Weird())
        assert out == "weird-fallback"


class TestPiiAndAuditWorkOffTheEventLoop:
    """detect_pii_categories/scan_pii_for_audit and AuditLogger.recent_matches
    used to run inline on
    gated_call's own coroutine -- synchronous, CPU-bound-ish work that
    blocked every other concurrently-dispatched request on the IPC server's
    single event loop for however long it took.

    Proven without wall-clock thresholds, which a stalled CI runner can miss
    either way: the slow stand-in waits for a ticker coroutine on the event
    loop to run while the stand-in is in progress. Off the loop, the ticker
    runs and releases it at once. Inline, nothing else can run on the loop
    while it waits, so it always times out.
    """

    @staticmethod
    async def _loop_ran_during_call(monkeypatch, target, name, returns) -> list[bool]:
        """Replaces `target.name` with a stand-in that returns `returns` once
        the event loop has run concurrently with it (or after a timeout),
        runs gated_call, and returns whether each call saw the loop run."""
        started = threading.Event()
        loop_ran = threading.Event()
        results: list[bool] = []

        def stand_in(*args, **kwargs):
            started.set()
            results.append(loop_ran.wait(timeout=2.0))
            return returns

        monkeypatch.setattr(target, name, stand_in)

        async def ticker():
            # Only a tick after the stand-in started counts: gated_call may
            # yield to the loop earlier, before it reaches the stand-in.
            while True:
                if started.is_set():
                    loop_ran.set()
                await asyncio.sleep(0.01)

        ticker_task = asyncio.create_task(ticker())
        try:
            await gate.gated_call(**base_kwargs(gate="review"))
        finally:
            ticker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ticker_task
        return results

    async def test_detect_pii_categories_does_not_block_concurrent_tasks(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "rule")))

        results = await self._loop_ran_during_call(monkeypatch, gate, "detect_pii_categories", [])

        assert results and all(results)

    async def test_recent_matches_does_not_block_concurrent_tasks(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "rule")))

        results = await self._loop_ran_during_call(monkeypatch, get_audit_logger(), "recent_matches", 0)

        assert results and all(results)


class TestCancellation:
    """gated_call's own asyncio.CancelledError handling -- what runs when
    the daemon's IPC server cancels this coroutine's Task in response to a
    "cancel" request (ipc.py's module docstring): the request still owes
    exactly one audit entry, now decision="cancelled" instead of the
    generic "error" fallback.
    """

    @pytest.mark.timeout(5)  # bounded by its own internal Event.wait(timeout=2.0)s, not the 30s suite default
    async def test_cancellation_while_waiting_on_the_popup_records_cancelled(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((False, "")))
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        release = threading.Event()
        # started is
        # set by slow_popup itself, the actual event this test needs to
        # synchronize on -- a fixed sleep here was only ever guessing how
        # long _run_in_popup_executor takes to actually reach slow_popup.
        started = threading.Event()

        def slow_popup(*a, **k):
            started.set()
            release.wait(timeout=2.0)
            return ("deny", None)

        monkeypatch.setattr(gate, "show_read_popup", slow_popup)

        task = asyncio.create_task(gated_call_or_pending(**base_kwargs(gate="review")))
        assert await wait_until_async(started.is_set, timeout=2.0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        release.set()  # let the still-blocked popup thread finish; don't leak it

        entries = read_audit_entries(audit_dir)
        assert entries[-1]["decision"] == "cancelled"

    @pytest.mark.timeout(5)  # bounded by its own internal Event.wait(timeout=2.0)s, not the 30s suite default
    async def test_cancellation_while_coalesced_onto_anothers_interaction_records_cancelled(
        self, monkeypatch, audit_dir,
    ):
        # A caller that isn't the one actually driving the interaction: a
        # coalesced caller (an identical concurrent call sharing the other
        # call's pending approval) -- cancelling it must not touch the
        # card the *other*, still-running caller is showing, and must still
        # leave exactly one audit entry.
        registry = PendingApprovalRegistry(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((False, "")))
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        # show_read_popup left un-mocked: the real WebApprovalUI-backed
        # implementation, which blocks until answered -- nothing in this
        # test ever answers it, so the driving call's own interaction never
        # completes either.

        driver = asyncio.create_task(gated_call_or_pending(**base_kwargs(gate="review")))
        assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)

        # A spy on
        # the real registry.wait_async -- called only after the coalesced
        # call has found the existing approval and started waiting on it --
        # replaces a fixed sleep that was only ever guessing when the event
        # loop would actually get around to running the freshly created
        # task that far.
        entered_wait = threading.Event()
        original_wait_async = registry.wait_async

        async def spy_wait_async(approval, timeout):
            entered_wait.set()
            return await original_wait_async(approval, timeout)

        monkeypatch.setattr(registry, "wait_async", spy_wait_async)

        coalesced = asyncio.create_task(gated_call_or_pending(**base_kwargs(gate="review")))
        assert await wait_until_async(entered_wait.is_set, timeout=2.0)
        coalesced.cancel()
        with pytest.raises(asyncio.CancelledError):
            await coalesced

        entries = read_audit_entries(audit_dir)
        assert len(entries) == 1
        assert entries[-1]["decision"] == "cancelled"
        assert len(registry.list_pending()) == 1  # the driving call's own card is untouched

        # Clean up the still-running driver.
        pending = registry.list_pending()[0]
        registry.answer(pending.id, "deny")
        driver.cancel()
        with contextlib.suppress(asyncio.CancelledError, RuntimeError):
            await driver


class TestRunInPopupExecutor:
    """gate._run_in_popup_executor -- the dedicated single-thread executor
    every native dialog call runs on, instead of asyncio.to_thread's default
    pool shared with every connector's own blocking I/O.
    """

    async def test_runs_the_call_and_returns_its_result(self):
        def fn(x, *, y):
            return x, y

        result = await gate._run_in_popup_executor(fn, 5, y=9)

        assert result == (5, 9)

    async def test_runs_on_a_dedicated_thread_not_the_default_pool(self):
        seen = {}

        def fn():
            seen["thread"] = threading.current_thread().name

        await gate._run_in_popup_executor(fn)

        assert seen["thread"].startswith("pf-popup")

    @pytest.mark.timeout(5)  # bounded by its own internal Event.wait(timeout=2.0)s, not the 30s suite default
    async def test_stays_prompt_while_the_default_to_thread_pool_is_saturated(self):
        # The scenario this executor exists for: a handful of slow
        # connector calls (a Slack rate-limit retry sleeping out
        # Retry-After, worst case) occupy every worker in the default
        # asyncio.to_thread pool. A popup dispatched at the same time must
        # not queue behind them.
        default_pool_size = min(32, (__import__("os").cpu_count() or 1) + 4)
        release = threading.Event()
        # all_started
        # fires only once every occupier has actually begun running (not
        # merely been submitted to the pool) -- a fixed sleep here was only
        # ever guessing how long the default pool takes to schedule all of
        # them, on whatever machine happens to run this test.
        started_count = 0
        started_lock = threading.Lock()
        all_started = threading.Event()

        def occupy_a_worker():
            nonlocal started_count
            with started_lock:
                started_count += 1
                if started_count == default_pool_size:
                    all_started.set()
            release.wait(timeout=2.0)

        # asyncio.create_task (not a bare asyncio.to_thread(...) coroutine
        # object, which doesn't run at all until awaited/gathered) so every
        # occupier is actually scheduled now, not only once the finally
        # block below gets around to gathering them -- a real, pre-existing
        # gap in this test found while replacing its old fixed sleep:
        # without this, the occupiers never even started before the popup
        # dispatch below, so the "saturated pool" this test is meant to
        # prove against wasn't actually saturated yet.
        occupiers = [asyncio.create_task(asyncio.to_thread(occupy_a_worker)) for _ in range(default_pool_size)]
        assert await wait_until_async(all_started.is_set, timeout=2.0)

        def popup():
            return "still responsive"

        try:
            result = await asyncio.wait_for(gate._run_in_popup_executor(popup), timeout=1.0)
        finally:
            release.set()
            await asyncio.gather(*occupiers)

        assert result == "still responsive"

    async def test_exceptions_propagate(self):
        def fn():
            raise ValueError("boom")

        with pytest.raises(ValueError, match="boom"):
            await gate._run_in_popup_executor(fn)


class TestConfigurePopupExecutor:
    """gate.configure_popup_executor -- daemon_main.py's own hook for tying
    _popup_executor's worker count to the real PendingApprovalRegistry's
    max_pending (settings.yaml's web.approvals.max_pending can override the
    module-import-time default -- see _popup_executor's own comment)."""

    def _isolate(self, monkeypatch):
        # Swaps in a throwaway starting executor before calling
        # configure_popup_executor, so its own "shut down the old one"
        # behavior never touches the real, process-wide _popup_executor
        # every other test in this module (and this process) depends on.
        # monkeypatch.setattr's teardown restores both globals to their
        # real originals regardless of what configure_popup_executor does
        # to them meanwhile.
        from concurrent.futures import ThreadPoolExecutor

        throwaway = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pf-popup-test-throwaway")
        monkeypatch.setattr(gate, "_popup_executor", throwaway)
        monkeypatch.setattr(gate, "_popup_executor_max_workers", 1)
        return throwaway

    def test_resizes_to_the_given_worker_count(self, monkeypatch):
        self._isolate(monkeypatch)
        gate.configure_popup_executor(3)
        try:
            assert gate._popup_executor_max_workers == 3
            assert gate._popup_executor._max_workers == 3
        finally:
            gate._popup_executor.shutdown(wait=False)

    def test_is_a_no_op_when_the_size_already_matches(self, monkeypatch):
        throwaway = self._isolate(monkeypatch)
        gate.configure_popup_executor(1)  # matches the throwaway's own size
        assert gate._popup_executor is throwaway
        throwaway.shutdown(wait=False)

    async def test_the_new_executor_is_immediately_the_one_used(self, monkeypatch):
        self._isolate(monkeypatch)
        gate.configure_popup_executor(2)
        try:
            seen = {}

            def fn():
                seen["thread"] = threading.current_thread().name

            await gate._run_in_popup_executor(fn)

            assert seen["thread"].startswith("pf-popup")
        finally:
            gate._popup_executor.shutdown(wait=False)


class TestAgentAttribution:
    """A gated call's audit row carries the agent in scope; an expiry-sweep row carries
    the agent that created the approval, not the one whose call happens to run the sweep."""

    async def test_gated_call_row_carries_scoped_agent(self, monkeypatch, audit_dir):
        from privacyfence.agent_identity import AgentSource, agent_scope, identify

        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        with agent_scope(identify("claude-code", "2.1.0", AgentSource.CLIENT_INFO)):
            assert await gate.gated_call(**base_kwargs()) is FILTERED

        [entry] = read_audit_entries(audit_dir)
        assert (entry["agent_id"], entry["agent_name"], entry["agent_version"], entry["agent_source"]) == (
            "claude-code", "Claude Code", "2.1.0", "client_info",
        )

    async def test_gated_call_without_scope_is_unknown(self, monkeypatch, audit_dir):
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator((True, "i_am_sender")))
        await gate.gated_call(**base_kwargs())

        [entry] = read_audit_entries(audit_dir)
        assert entry["agent_id"] == "" and entry["agent_source"] == ""

    @pytest.mark.parametrize("ledgered", [False, True])
    def test_expiry_sweep_row_carries_the_creating_agent(self, audit_dir, ledgered):
        from privacyfence.agent_identity import AgentSource, agent_scope, current_agent, identify

        x = identify("claude-code", "", AgentSource.CLIENT_INFO)
        y = identify("ChatGPT", "1.0", AgentSource.OAUTH_CLIENT)
        registry = PendingApprovalRegistry(hold_window=0.0, pending_ttl=300.0, ledger_ttl=300.0)
        with agent_scope(y):
            approval, created = registry.register_or_coalesce(
                dedupe_key="k", connector="gmail", tool="gmail_get_message", gate_kind="review",
                request_id="req-y", summary="s", tool_name="Read Gmail message",
            )
        assert created and approval.agent == y
        if ledgered:
            registry.answer(approval.id, "accept")
            registry.finalize(approval.id, "accept")
            approval.ledger_expires_at = 0.0
        else:
            approval.expires_at = 0.0

        with agent_scope(x):
            gate._pop_registry_expirations(registry)
            assert current_agent() == x  # the sweep's own scope is restored

        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "expired"
        assert entry["request_id"] == "req-y"
        assert (entry["agent_id"], entry["agent_name"], entry["agent_version"], entry["agent_source"]) == (
            "chatgpt", "ChatGPT", "1.0", "oauth_client",
        )


class TestDenyFeedback:
    """ADR 0083/0084: a human's deny feedback reaches the agent through
    GateDeniedError.by_user on the synchronous path and on a re-issue inside
    the ledger TTL; the audit log records only that it was given."""

    NOTE = "Only send it to Anna -- MARKER-7f3e"
    FB = DenialFeedback("wrong_target", NOTE)
    DEFAULT = "Request denied by user. Don't retry the same call; ask the user how to proceed."

    def _registry(self, monkeypatch, **overrides):
        kwargs = dict(hold_window=5.0, pending_ttl=5.0, ledger_ttl=5.0)
        kwargs.update(overrides)
        registry = PendingApprovalRegistry(**kwargs)
        approval_ui.init_approval_ui(WebApprovalUI(registry=registry))
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        return registry

    async def _deny_first_pending(self, registry, feedback):
        assert await wait_until_async(lambda: bool(registry.list_pending()), timeout=2.0)
        [card] = registry.list_pending()
        assert registry.answer(card.id, "deny", feedback=feedback)
        return card.id

    def _assert_note_absent(self, audit_dir, caplog):
        raw = "".join(p.read_text(encoding="utf-8") for p in audit_dir.glob("*.jsonl"))
        assert "MARKER-7f3e" not in raw
        assert all("MARKER-7f3e" not in r.getMessage() for r in caplog.records)

    @staticmethod
    def _backdate(approval, *, seconds):
        # Moves the decision into the past, keeping its ledger lifetime, so
        # the reused-denial sentence's age is deterministic.
        approval.decided_at -= seconds
        approval.ledger_expires_at -= seconds

    def test_by_user_builds_the_message(self):
        exc = gate.GateDeniedError.by_user(self.FB)
        assert isinstance(exc, gate.GateDeniedError)
        assert str(exc) == denial_message(self.FB)
        assert str(gate.GateDeniedError.by_user(DenialFeedback())) == self.DEFAULT

    @pytest.mark.parametrize("gate_kind,tool", [("review", "gmail_get_message"), ("popup", "gmail_create_draft")])
    async def test_sync_path_raises_with_the_feedback_and_audits_only_its_shape(
        self, monkeypatch, audit_dir, caplog, gate_kind, tool,
    ):
        caplog.set_level("DEBUG")
        registry = self._registry(monkeypatch)
        with pytest.raises(gate.GateDeniedError) as excinfo:
            await asyncio.gather(
                gated_call_or_pending(**base_kwargs(gate=gate_kind, tool=tool)),
                self._deny_first_pending(registry, self.FB),
            )
        assert str(excinfo.value) == denial_message(self.FB)
        assert str(excinfo.value).startswith("Request denied by user.")

        [entry] = read_audit_entries(audit_dir)
        assert entry["decision"] == "rejected"
        assert entry["deny_intent"] == "wrong_target"
        assert entry["deny_note_chars"] == len(self.NOTE)
        self._assert_note_absent(audit_dir, caplog)

    @pytest.mark.parametrize("gate_kind,tool", [("review", "gmail_get_message"), ("popup", "gmail_create_draft")])
    async def test_plain_deny_gets_the_default_text(self, monkeypatch, audit_dir, gate_kind, tool):
        registry = self._registry(monkeypatch)
        with pytest.raises(gate.GateDeniedError) as excinfo:
            await asyncio.gather(
                gated_call_or_pending(**base_kwargs(gate=gate_kind, tool=tool)),
                self._deny_first_pending(registry, DenialFeedback()),
            )
        assert str(excinfo.value) == self.DEFAULT
        [entry] = read_audit_entries(audit_dir)
        assert (entry["deny_intent"], entry["deny_note_chars"]) == ("", 0)

    @pytest.mark.parametrize("gate_kind,tool", [("review", "gmail_get_message"), ("popup", "gmail_create_draft")])
    async def test_no_registry_path_gets_the_default_text(self, monkeypatch, audit_dir, gate_kind, tool):
        # interact(None): the registry-less ApprovalUI has no approval a
        # decide POST could attach feedback to.
        monkeypatch.setattr(gate, "_evaluate_auto_accept", FakeEvaluator())
        monkeypatch.setattr(gate.policy_propose, "proposals_for", lambda *a, **k: [])
        monkeypatch.setattr(gate, "show_read_popup", lambda *a, **k: ("deny", None))
        monkeypatch.setattr(gate, "show_popup", lambda *a, **k: ("deny", None))
        with pytest.raises(gate.GateDeniedError) as excinfo:
            await gated_call_or_pending(**base_kwargs(gate=gate_kind, tool=tool))
        assert str(excinfo.value) == self.DEFAULT

    @pytest.mark.parametrize("gate_kind,tool", [("review", "gmail_get_message"), ("popup", "gmail_create_draft")])
    async def test_reissue_inside_the_ledger_ttl_raises_the_same_message(
        self, monkeypatch, audit_dir, caplog, gate_kind, tool,
    ):
        caplog.set_level("DEBUG")
        registry = self._registry(monkeypatch, hold_window=0.05, ledger_ttl=300.0)
        kwargs = base_kwargs(gate=gate_kind, tool=tool)

        first = await gated_call_or_pending(**kwargs)
        assert first["status"] == "approval_pending"
        approval = registry.get(first["approval_id"])
        registry.answer(approval.id, "deny", feedback=self.FB)
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)

        self._backdate(approval, seconds=120.0)

        with pytest.raises(gate.GateDeniedError) as excinfo:
            await gated_call_or_pending(**kwargs)
        # Taken from the ledger: the human's feedback, plus the sentence
        # saying it is an earlier decision reused (ADR 0090).
        assert str(excinfo.value) == denial_message(self.FB, EarlierDecision(120.0, 300.0))

        entries = read_audit_entries(audit_dir)
        assert [e["decision"] for e in entries] == ["approval_pending", "rejected"]
        assert (entries[0]["deny_intent"], entries[0]["deny_note_chars"]) == ("", 0)
        assert (entries[1]["deny_intent"], entries[1]["deny_note_chars"]) == ("wrong_target", len(self.NOTE))
        self._assert_note_absent(audit_dir, caplog)

    async def test_identical_read_after_a_decided_deny_says_the_denial_was_reused(self, monkeypatch, audit_dir):
        # ADR 0090: the first call is denied while it waits (no reuse
        # sentence); an identical read afterwards -- e.g. from a new session --
        # replays that denial from the ledger without a card, and says so.
        registry = self._registry(monkeypatch, ledger_ttl=300.0)
        kwargs = base_kwargs(gate="review", tool="gmail_get_message")
        with pytest.raises(gate.GateDeniedError) as first:
            await asyncio.gather(gated_call_or_pending(**kwargs), self._deny_first_pending(registry, DenialFeedback()))
        assert str(first.value) == self.DEFAULT

        [denied] = [a for a in registry._pending.values() if a.final_decision == "deny"]
        self._backdate(denied, seconds=120.0)

        with pytest.raises(gate.GateDeniedError) as second:
            await gated_call_or_pending(**kwargs)
        assert registry.list_pending() == []  # no new card
        assert str(second.value) == (
            "Request denied by user. This is not an error and the user was not asked again: "
            "PrivacyFence reused the user's denial of an identical request made 2 minutes ago, as it "
            "does for identical requests for 5 minutes after a decision. Don't retry the same call; "
            "ask the user how to proceed."
        )

    async def test_uncollected_deny_expires_with_the_feedback_shape(self, monkeypatch, audit_dir, caplog):
        caplog.set_level("DEBUG")
        registry = self._registry(monkeypatch, hold_window=0.05, ledger_ttl=0.05)
        first = await gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft"))
        approval = registry.get(first["approval_id"])
        registry.answer(approval.id, "deny", feedback=self.FB)
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)

        await asyncio.sleep(0.1)  # past the ledger TTL, nobody collected it
        gate._pop_registry_expirations(registry)

        entries = read_audit_entries(audit_dir)
        assert [e["decision"] for e in entries] == ["approval_pending", "expired"]
        assert entries[1]["deny_intent"] == "wrong_target"
        assert entries[1]["deny_note_chars"] == len(self.NOTE)
        self._assert_note_absent(audit_dir, caplog)

    async def test_uncollected_approval_expires_without_feedback_fields(self, monkeypatch, audit_dir):
        registry = self._registry(monkeypatch, hold_window=0.05, ledger_ttl=0.05)
        first = await gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft"))
        approval = registry.get(first["approval_id"])
        registry.answer(approval.id, "accept")
        assert await wait_until_async(lambda: approval.final_decision is not None, timeout=2.0)
        await asyncio.sleep(0.1)
        gate._pop_registry_expirations(registry)
        expired = read_audit_entries(audit_dir)[-1]
        assert expired["decision"] == "expired"
        assert (expired["deny_intent"], expired["deny_note_chars"]) == ("", 0)

    async def test_crash_to_deny_carries_no_feedback(self, monkeypatch, audit_dir):
        # The interaction itself failed after a noted deny was posted: the
        # deny that results is not the human's, so the agent gets the default.
        self._registry(monkeypatch)
        seen = []

        def crashing_popup(*args, approval=None, **kwargs):
            seen.append(approval)
            approval.answer("deny", feedback=self.FB)
            raise RuntimeError("card renderer blew up")

        monkeypatch.setattr(gate, "show_popup", crashing_popup)
        with pytest.raises(gate.GateDeniedError) as excinfo:
            await gated_call_or_pending(**base_kwargs(gate="popup", tool="gmail_create_draft"))
        [approval] = seen
        assert str(excinfo.value) == self.DEFAULT
        assert approval.deny_feedback == DenialFeedback()
        assert read_audit_entries(audit_dir)[-1]["deny_note_chars"] == 0


class TestTokenRows:
    """A token holds its own copy of its rows (ADR 0236): a later change to the person's
    Auto-accept row never reaches it."""

    @pytest.fixture(autouse=True)
    def _reset(self):
        yield
        auto_accept.set_policy_v2_store_rules([])

    def test_adding_a_verb_to_the_global_row_does_not_widen_the_token(self):
        scope, value = "drive.folder", ["FOLDER1"]
        row = scope_rows.ScopeRow(
            id=scope_rows.row_id_for(scope, value), scope=scope, value=value, verbs=frozenset({Verb.READ}),
            operations=scope_rows.implied_operations(scope, [Verb.READ]),
        )
        auto_accept.set_policy_v2_store_rules(scope_rows.compile_rows([row]))
        token = dataclasses.replace(_scoped_token(), rules=(row,))
        before = gate._rules_in_scope(token)

        (widened,) = scope_rows.set_verbs([row], row.id, [Verb.READ, Verb.DOWNLOAD]) or [None]
        auto_accept.set_policy_v2_store_rules(scope_rows.compile_rows([widened]))

        assert gate._rules_in_scope(token) == before == scope_rows.compile_rows([row])
        assert gate._rules_in_scope(None) == scope_rows.compile_rows([widened]) != before
