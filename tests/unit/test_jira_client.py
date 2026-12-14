"""Tests for JiraClient's ADF parsing, refresh-and-retry token logic, and
result normalization.

The refresh-on-401 behavior (_request/_try_refresh) is a direct regression
target: commit 862ff43 fixed Jira/Confluence forcing re-authentication on
every restart because neither client refreshed its (short-lived) Atlassian
access token. These tests exercise _try_refresh and _request against a real
JiraClient instance (constructing atlassian.Jira for real does no network
I/O) with jira_client_module.atlassian_refresh/load_token_file/
save_token_file monkeypatched at their call sites.
"""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from privacyfence import jira_client as jira_client_module
from privacyfence.atlassian_oauth import AtlassianOAuthError
from privacyfence.atlassian_users import AtlassianUser, AtlassianUserDirectory
from privacyfence.atlassian_users import UNKNOWN_USER_LABEL, mask_emails
from privacyfence.jira_client import (
    SEARCH_FIELDS,
    JiraClient,
    JiraClientError,
    JiraComment,
    JiraField,
    JiraFieldProblemError,
    JiraIssue,
    JiraProject,
    JiraTransition,
    _api_error_text,
    _text_to_adf,
    simplify_field_value,
)

TEXTAREA = "com.atlassian.jira.plugin.system.customfieldtypes:textarea"
LIVE_FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "live" / "jira"


def make_client(config: dict | None = None, token_file: str | None = None) -> JiraClient:
    base = {"access_token": "tok", "cloud_id": "cloud-1", "site_url": "https://acme.atlassian.net"}
    base.update(config or {})
    client = JiraClient(config=base, token_file=token_file)
    client._client = MagicMock()
    return client


def unauthorized_error() -> Exception:
    exc = Exception("401 Unauthorized")
    response = MagicMock()
    response.status_code = 401
    exc.response = response
    return exc


# ---------------------------------------------------------------------------- #
# Construction
# ---------------------------------------------------------------------------- #

class TestConstruction:
    def test_missing_access_token_raises(self):
        with pytest.raises(JiraClientError, match="not authenticated"):
            JiraClient(config={"cloud_id": "c1"})

    def test_missing_cloud_id_raises(self):
        with pytest.raises(JiraClientError, match="not authenticated"):
            JiraClient(config={"access_token": "t"})

    def test_base_url_prefers_site_url_over_api_url(self):
        client = JiraClient(config={"access_token": "t", "cloud_id": "c1", "site_url": "https://acme.atlassian.net/"})
        assert client._base_url == "https://acme.atlassian.net"

    def test_default_directory_is_memory_only(self):
        client = JiraClient(config={"access_token": "t", "cloud_id": "c1"})
        assert isinstance(client._users, AtlassianUserDirectory)
        assert client._users._cache_file == ""

    def test_passed_directory_is_used(self):
        directory = AtlassianUserDirectory(cloud_id="c1")
        client = JiraClient(config={"access_token": "t", "cloud_id": "c1"}, user_directory=directory)
        assert client._users is directory

    def test_base_url_falls_back_to_api_url_without_site_url(self):
        client = JiraClient(config={"access_token": "t", "cloud_id": "c1"})
        assert client._base_url == "https://api.atlassian.com/ex/jira/c1"


# ---------------------------------------------------------------------------- #
# _text_to_adf
# ---------------------------------------------------------------------------- #

class TestTextToAdf:
    def test_wraps_plain_text_in_single_paragraph(self):
        assert _text_to_adf("hello") == {
            "type": "doc", "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": "hello"}]}],
        }

    def test_markup_becomes_text_mention_text_nodes(self):
        adf = _text_to_adf("hi @[Jane](557058:abcdefgh) bye")
        assert adf["content"][0]["content"] == [
            {"type": "text", "text": "hi "},
            {"type": "mention", "attrs": {"id": "557058:abcdefgh", "text": "@Jane"}},
            {"type": "text", "text": " bye"},
        ]

    def test_names_override_the_label(self):
        adf = _text_to_adf("@[Fake](557058:abcdefgh)", {"557058:abcdefgh": "Real"})
        assert adf["content"][0]["content"] == [
            {"type": "mention", "attrs": {"id": "557058:abcdefgh", "text": "@Real"}},
        ]

    def test_names_without_the_id_keep_the_label(self):
        adf = _text_to_adf("@[Fake](557058:abcdefgh)", {"other": "Real"})
        assert adf["content"][0]["content"][0]["attrs"]["text"] == "@Fake"

    def test_default_keeps_multiline_text_in_one_paragraph(self):
        assert _text_to_adf("A\nB")["content"] == [
            {"type": "paragraph", "content": [{"type": "text", "text": "A\nB"}]}
        ]

    def test_line_paragraphs_make_one_paragraph_per_line(self):
        adf = _text_to_adf("A\nB", line_paragraphs=True)
        assert adf["content"] == [
            {"type": "paragraph", "content": [{"type": "text", "text": "A"}]},
            {"type": "paragraph", "content": [{"type": "text", "text": "B"}]},
        ]

    def test_line_paragraphs_empty_line_is_an_empty_paragraph(self):
        content = _text_to_adf("A\n\nB", line_paragraphs=True)["content"]
        assert len(content) == 3
        assert content[1] == {"type": "paragraph", "content": []}

    def test_line_paragraphs_trailing_newline(self):
        content = _text_to_adf("A\n", line_paragraphs=True)["content"]
        assert len(content) == 2
        assert content[-1]["content"] == []

    def test_line_paragraphs_crlf(self):
        content = _text_to_adf("A\r\nB", line_paragraphs=True)["content"]
        assert [p["content"][0]["text"] for p in content] == ["A", "B"]

    def test_line_paragraphs_keep_mentions(self):
        content = _text_to_adf("Hi @[Jane](557058:abcdefgh)\nBye", line_paragraphs=True)["content"]
        assert content[0]["content"][1] == {
            "type": "mention", "attrs": {"id": "557058:abcdefgh", "text": "@Jane"},
        }
        assert content[1]["content"] == [{"type": "text", "text": "Bye"}]


# ---------------------------------------------------------------------------- #
# _extract_adf_text: recursive ADF walking
# ---------------------------------------------------------------------------- #

class TestExtractAdfText:
    def test_single_text_node(self):
        assert JiraClient._extract_adf_text({"type": "text", "text": "hi"}) == "hi"

    def test_paragraph_with_multiple_text_children_joined_with_space(self):
        node = {"type": "paragraph", "content": [
            {"type": "text", "text": "hello"}, {"type": "text", "text": "world"},
        ]}
        assert JiraClient._extract_adf_text(node) == "hello world"

    def test_nested_document_structure(self):
        node = {
            "type": "doc", "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": "line one"}]},
                {"type": "paragraph", "content": [{"type": "text", "text": "line two"}]},
            ],
        }
        assert JiraClient._extract_adf_text(node) == "line one line two"

    def test_empty_content_yields_empty_string(self):
        assert JiraClient._extract_adf_text({"type": "doc", "content": []}) == ""

    def test_non_dict_input_stringified(self):
        assert JiraClient._extract_adf_text("already a string") == "already a string"


# ---------------------------------------------------------------------------- #
# _parse_project / _parse_issue / _parse_comment
# ---------------------------------------------------------------------------- #

JANE_ID = "557058:f58131cb-b67d-4c8b-a6d3-0a3b1f4b2a11"
JOHN_ID = "5b10ac8d82e05b22cc7d4ef5"


def mention_node(account_id: str | None, text: str | None = "@Jane") -> dict:
    attrs: dict = {}
    if account_id is not None:
        attrs["id"] = account_id
    if text is not None:
        attrs["text"] = text
    return {"type": "mention", "attrs": attrs}


def adf_doc(*nodes: dict) -> dict:
    return {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": list(nodes)}]}


def fake_bulk(monkeypatch, names: dict[str, str]) -> list[list[str]]:
    calls: list[list[str]] = []

    def fetch(session, cloud_id, account_ids):
        calls.append(list(account_ids))
        return [AtlassianUser(i, names[i]) for i in account_ids if i in names]

    monkeypatch.setattr("privacyfence.atlassian_users.fetch_users_bulk", fetch)
    return calls


class TestExtractAdfTextMentions:
    def test_name_from_lookup_wins(self):
        node = mention_node(JANE_ID, "@jane")
        assert JiraClient._extract_adf_text(node, {JANE_ID: "Jane Doe"}) == f"@[Jane Doe]({JANE_ID})"

    def test_falls_back_to_node_text_without_at(self):
        assert JiraClient._extract_adf_text(mention_node(JANE_ID, "@Jane")) == f"@[Jane]({JANE_ID})"

    def test_unknown_user_when_no_name_and_no_text(self):
        node = mention_node(JANE_ID, None)
        assert JiraClient._extract_adf_text(node) == f"@[unknown user]({JANE_ID})"

    def test_email_shaped_label_is_masked_when_no_name_is_known(self):
        out = JiraClient._extract_adf_text(mention_node(JANE_ID, "@jane@customer.com"))
        assert "customer.com" not in out and "Customer account" in out

    def test_email_shaped_label_masked_for_invalid_id_too(self):
        out = JiraClient._extract_adf_text(mention_node("short", "@jane@customer.com"))
        assert "customer.com" not in out
        assert out == "@unknown user"

    def test_invalid_id_renders_node_text(self):
        assert JiraClient._extract_adf_text(mention_node("short", "@Jane")) == "@Jane"
        assert JiraClient._extract_adf_text(mention_node(None, "@Jane")) == "@Jane"
        assert JiraClient._extract_adf_text({"type": "mention"}) == ""

    @pytest.mark.parametrize("account_id", ["bad id", JANE_ID])
    def test_non_string_label_does_not_raise(self, account_id):
        node = {"type": "mention", "attrs": {"id": account_id, "text": 5}}
        out = JiraClient._extract_adf_text(node)
        assert out == ("" if account_id == "bad id" else f"@[unknown user]({account_id})")

    def test_display_mode_renders_at_name_and_leaves_literal_markup(self):
        literal = "@[Label](0123456789)"
        doc = adf_doc({"type": "text", "text": literal}, mention_node(JANE_ID))
        out = JiraClient._extract_adf_text(doc, {JANE_ID: "Jane Doe"}, display=True)
        assert out == f"{literal} @Jane Doe"

    def test_nested_among_text(self):
        doc = adf_doc({"type": "text", "text": "Hi"}, mention_node(JANE_ID), {"type": "text", "text": "thanks"})
        out = JiraClient._extract_adf_text(doc, {JANE_ID: "Jane Doe"})
        assert out == f"Hi @[Jane Doe]({JANE_ID}) thanks"


class TestCollectAdfMentionIds:
    def test_order_and_dedup(self):
        doc = adf_doc(mention_node(JANE_ID), mention_node(JOHN_ID), mention_node(JANE_ID))
        assert JiraClient._collect_adf_mention_ids(doc) == [JANE_ID, JOHN_ID]

    def test_invalid_ids_and_non_dicts_skipped(self):
        doc = adf_doc(mention_node("x"), mention_node(None), {"type": "text", "text": "t"})
        doc["content"].append("stray")
        assert JiraClient._collect_adf_mention_ids(doc) == []
        assert JiraClient._collect_adf_mention_ids("nope") == []


class TestParseProject:
    def test_full_project(self):
        client = make_client()
        raw = {"key": "ENG", "name": "Engineering", "projectTypeKey": "software",
               "description": "desc", "lead": {"displayName": "Jane"}}
        assert client._parse_project(raw) == JiraProject(
            key="ENG", name="Engineering", project_type="software", description="desc", lead="Jane",
        )

    def test_short_summary(self):
        assert JiraProject(key="ENG", name="Engineering").short_summary() == "[ENG] Engineering"


class TestParseIssue:
    def test_basic_fields_without_description(self):
        client = make_client()
        raw = {"key": "ENG-1", "fields": {
            "summary": "Fix bug", "status": {"name": "In Progress"}, "issuetype": {"name": "Bug"},
            "priority": {"name": "High"}, "assignee": {"displayName": "Jane"},
            "reporter": {"displayName": "Bob"}, "labels": ["urgent"],
            "created": "c", "updated": "u",
        }}
        issue = client._parse_issue(raw)
        assert issue.key == "ENG-1"
        assert issue.description == ""
        assert issue.url == "https://acme.atlassian.net/browse/ENG-1"
        assert issue.labels == ["urgent"]

    def test_parse_issue_records_reporter_and_assignee_account_ids(self):
        client = make_client()
        raw = {"key": "ENG-1", "fields": {
            "assignee": {"displayName": "Jane", "accountId": "acct-a"},
            "reporter": {"displayName": "Bob", "accountId": "acct-r"},
        }}
        issue = client._parse_issue(raw)
        assert issue.assignee_account_id == "acct-a"
        assert issue.reporter_account_id == "acct-r"
        assert "reporter_account_id" not in asdict(issue)
        assert "assignee_account_id" not in asdict(issue)
        unassigned = client._parse_issue({"key": "ENG-2", "fields": {"assignee": None}})
        assert unassigned.assignee_account_id == ""
        assert unassigned.reporter_account_id == ""

    def test_description_extracted_from_adf_when_requested(self):
        client = make_client()
        raw = {"key": "ENG-1", "fields": {
            "description": {"type": "doc", "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": "the bug details"}]},
            ]},
        }}
        issue = client._parse_issue(raw, include_description=True)
        assert issue.description == "the bug details"

    def test_plain_string_description_used_as_is(self):
        client = make_client()
        raw = {"key": "ENG-1", "fields": {"description": "plain text description"}}
        issue = client._parse_issue(raw, include_description=True)
        assert issue.description == "plain text description"

    def test_description_omitted_unless_requested(self):
        client = make_client()
        raw = {"key": "ENG-1", "fields": {"description": "should not appear"}}
        issue = client._parse_issue(raw, include_description=False)
        assert issue.description == ""

    def test_missing_key_yields_empty_url(self):
        client = make_client()
        issue = client._parse_issue({"fields": {}})
        assert issue.url == ""

    def test_short_summary_truncates_long_summary(self):
        long_summary = "x" * 100
        issue = JiraIssue(key="ENG-1", summary=long_summary, status="Open", issue_type="Bug")
        assert issue.short_summary().endswith("…")
        assert issue.short_summary().startswith("ENG-1 (Open):")


class TestParseComment:
    def test_adf_body_extracted(self):
        raw = {
            "id": "c1", "author": {"displayName": "Jane"},
            "body": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "nice work"}]}]},
            "created": "c", "updated": "u",
        }
        comment = JiraClient._parse_comment(raw)
        assert comment == JiraComment(id="c1", author="Jane", body="nice work", created="c", updated="u")

    def test_plain_string_body_used_as_is(self):
        comment = JiraClient._parse_comment({"id": "c1", "body": "plain comment"})
        assert comment.body == "plain comment"


# ---------------------------------------------------------------------------- #
# _try_refresh: the reauth-on-restart regression target
# ---------------------------------------------------------------------------- #

class TestTryRefresh:
    def test_missing_client_credentials_returns_false(self):
        client = make_client({"refresh_token": "rt"})
        assert client._try_refresh() is False

    def test_missing_refresh_token_returns_false(self):
        client = make_client({"client_id": "ci", "client_secret": "cs"})
        assert client._try_refresh() is False

    def test_successful_refresh_updates_config_and_session_header(self, monkeypatch):
        monkeypatch.setattr(jira_client_module, "atlassian_refresh",
                             lambda cid, cs, rt: {"access_token": "new-tok", "refresh_token": "new-rt"})
        client = make_client({"client_id": "ci", "client_secret": "cs", "refresh_token": "rt"})

        assert client._try_refresh() is True
        assert client._config["access_token"] == "new-tok"
        assert client._config["refresh_token"] == "new-rt"
        assert client._session.headers["Authorization"] == "Bearer new-tok"

    def test_successful_refresh_persists_to_shared_token_file(self, monkeypatch, tmp_path):
        monkeypatch.setattr(jira_client_module, "atlassian_refresh",
                             lambda cid, cs, rt: {"access_token": "new-tok", "refresh_token": "new-rt"})
        token_file = str(tmp_path / "atlassian_token.json")
        client = make_client(
            {"client_id": "ci", "client_secret": "cs", "refresh_token": "rt", "account_email": "me@x.com", "account_id": "acct-1"},
            token_file=token_file,
        )
        monkeypatch.setattr(
            jira_client_module, "load_token_file",
            lambda path: (_ for _ in ()).throw(AtlassianOAuthError("no file yet")),
        )
        saved = {}
        monkeypatch.setattr(jira_client_module, "save_token_file", lambda path, record: saved.update(record))

        client._try_refresh()

        assert saved == {
            "access_token": "new-tok", "refresh_token": "new-rt",
            "cloud_id": "cloud-1", "site_url": "https://acme.atlassian.net", "account_email": "me@x.com",
            "account_id": "acct-1", "scopes": [],
        }

    def test_refresh_keeps_the_account_id_from_disk_when_config_lacks_it(self, monkeypatch, tmp_path):
        monkeypatch.setattr(jira_client_module, "atlassian_refresh",
                             lambda cid, cs, rt: {"access_token": "new-tok", "refresh_token": "new-rt"})
        monkeypatch.setattr(
            jira_client_module, "load_token_file",
            lambda path: {"refresh_token": "rt", "account_id": "acct-disk"},
        )
        saved = {}
        monkeypatch.setattr(jira_client_module, "save_token_file", lambda path, record: saved.update(record))
        client = make_client(
            {"client_id": "ci", "client_secret": "cs", "refresh_token": "rt"},
            token_file=str(tmp_path / "atlassian_token.json"),
        )

        client._try_refresh()

        assert saved["account_id"] == "acct-disk"

    def test_refresh_keeps_the_recorded_scopes(self, monkeypatch, tmp_path):
        monkeypatch.setattr(jira_client_module, "atlassian_refresh",
                             lambda cid, cs, rt: {"access_token": "new-tok", "refresh_token": "new-rt"})
        monkeypatch.setattr(
            jira_client_module, "load_token_file",
            lambda path: (_ for _ in ()).throw(AtlassianOAuthError("no file yet")),
        )
        saved = {}
        monkeypatch.setattr(jira_client_module, "save_token_file", lambda path, record: saved.update(record))
        client = make_client(
            {"client_id": "ci", "client_secret": "cs", "refresh_token": "rt", "scopes": ["read:cmdb-object:jira"]},
            token_file=str(tmp_path / "atlassian_token.json"),
        )

        client._try_refresh()

        assert saved["scopes"] == ["read:cmdb-object:jira"]

    def test_picks_up_refresh_token_already_rotated_by_confluence_client(self, monkeypatch, tmp_path):
        # Jira/Confluence share one token file; if Confluence refreshed first
        # (rotating the refresh token), Jira must use the *new* one rather
        # than retry the now-spent token from its own config.
        captured_refresh_token = {}
        def fake_refresh(cid, cs, rt):
            captured_refresh_token["used"] = rt
            return {"access_token": "new-tok", "refresh_token": "newer-rt"}
        monkeypatch.setattr(jira_client_module, "atlassian_refresh", fake_refresh)
        monkeypatch.setattr(jira_client_module, "load_token_file", lambda path: {"refresh_token": "rotated-by-confluence"})
        monkeypatch.setattr(jira_client_module, "save_token_file", lambda path, record: None)

        client = make_client(
            {"client_id": "ci", "client_secret": "cs", "refresh_token": "stale-rt"},
            token_file=str(tmp_path / "shared_token.json"),
        )

        client._try_refresh()

        assert captured_refresh_token["used"] == "rotated-by-confluence"

    def test_refresh_api_failure_returns_false(self, monkeypatch):
        def raiser(cid, cs, rt):
            raise AtlassianOAuthError("refresh failed")
        monkeypatch.setattr(jira_client_module, "atlassian_refresh", raiser)
        client = make_client({"client_id": "ci", "client_secret": "cs", "refresh_token": "rt"})
        assert client._try_refresh() is False

    def test_refresh_response_without_access_token_returns_false(self, monkeypatch):
        monkeypatch.setattr(jira_client_module, "atlassian_refresh", lambda cid, cs, rt: {})
        client = make_client({"client_id": "ci", "client_secret": "cs", "refresh_token": "rt"})
        assert client._try_refresh() is False


# ---------------------------------------------------------------------------- #
# _request: refresh-and-retry wrapper
# ---------------------------------------------------------------------------- #

class TestRequest:
    def test_happy_path_returns_fn_result(self):
        client = make_client()
        assert client._request(lambda: "ok") == "ok"

    def test_401_triggers_refresh_and_retry_succeeds(self, monkeypatch):
        client = make_client({"client_id": "ci", "client_secret": "cs", "refresh_token": "rt"})
        monkeypatch.setattr(client, "_try_refresh", lambda: True)

        calls = {"n": 0}
        def fn():
            calls["n"] += 1
            if calls["n"] == 1:
                raise unauthorized_error()
            return "retried-ok"

        assert client._request(fn) == "retried-ok"
        assert calls["n"] == 2

    def test_401_but_refresh_fails_reraises_original(self, monkeypatch):
        client = make_client()
        monkeypatch.setattr(client, "_try_refresh", lambda: False)

        def fn():
            raise unauthorized_error()

        with pytest.raises(Exception, match="401"):
            client._request(fn)

    def test_non_401_error_reraises_without_attempting_refresh(self, monkeypatch):
        client = make_client()
        refresh_called = []
        monkeypatch.setattr(client, "_try_refresh", lambda: refresh_called.append(1) or True)

        def fn():
            raise ValueError("some other error")

        with pytest.raises(ValueError):
            client._request(fn)
        assert refresh_called == []


# ---------------------------------------------------------------------------- #
# check_connection / list_projects / search_issues / get_issue /
# get_issue_comments / create_issue / add_comment / update_issue
# ---------------------------------------------------------------------------- #

class TestCheckConnection:
    def test_returns_display_name_and_base_url(self):
        client = make_client()
        client._client.myself.return_value = {"displayName": "Jane Doe"}
        assert client.check_connection() == "Jane Doe @ https://acme.atlassian.net"

    def test_check_connection_records_the_account_id(self):
        client = make_client()
        client._client.myself.return_value = {"displayName": "Jane Doe", "accountId": "acct-1"}
        client.check_connection()
        assert client.account_id == "acct-1"

    def test_check_connection_persists_a_missing_account_id(self, monkeypatch, tmp_path):
        on_disk = {"access_token": "disk-tok", "refresh_token": "disk-rt", "cloud_id": "cloud-1", "scopes": ["s"]}
        saved = {}
        monkeypatch.setattr(jira_client_module, "load_token_file", lambda path: on_disk)
        monkeypatch.setattr(jira_client_module, "save_token_file", lambda path, record: saved.update(record))
        client = make_client(token_file=str(tmp_path / "t.json"))
        client._client.myself.return_value = {"displayName": "Jane Doe", "accountId": "acct-1"}

        client.check_connection()

        assert saved == {**on_disk, "account_id": "acct-1"}

    def test_check_connection_does_not_rewrite_an_unchanged_account_id(self, monkeypatch, tmp_path):
        saves = []
        monkeypatch.setattr(jira_client_module, "save_token_file", lambda path, record: saves.append(record))
        client = make_client({"account_id": "acct-1"}, token_file=str(tmp_path / "t.json"))
        client._client.myself.return_value = {"displayName": "Jane Doe", "accountId": "acct-1"}

        client.check_connection()

        assert saves == []

    def test_check_connection_survives_a_failed_account_id_save(self, monkeypatch, tmp_path):
        def failing_save(path, record):
            raise OSError("disk full")
        monkeypatch.setattr(jira_client_module, "load_token_file", lambda path: {"refresh_token": "rt"})
        monkeypatch.setattr(jira_client_module, "save_token_file", failing_save)
        client = make_client(token_file=str(tmp_path / "t.json"))
        client._client.myself.return_value = {"displayName": "Jane Doe", "accountId": "acct-1"}

        assert client.check_connection() == "Jane Doe @ https://acme.atlassian.net"
        assert client.account_id == "acct-1"

    def test_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.myself.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="Jira connection check failed"):
            client.check_connection()


class TestListProjects:
    def test_clamps_max_results_after_fetch(self):
        client = make_client()
        client._client.projects.return_value = [{"key": f"P{i}", "name": f"Proj {i}"} for i in range(10)]
        projects = client.list_projects(max_results=3)
        assert len(projects) == 3

    def test_http_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.projects.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="list_projects failed"):
            client.list_projects()


class TestGetProject:
    def test_reads_one_project_by_key(self):
        client = make_client()
        client._client.project.return_value = {"key": "VWHCM", "name": "VWHCM"}
        assert client.get_project("VWHCM").name == "VWHCM"
        client._client.project.assert_called_once_with("VWHCM")

    def test_a_404_stays_the_errors_cause(self):
        client = make_client()
        error = RuntimeError("404 Not Found")
        error.response = SimpleNamespace(status_code=404)
        client._client.project.side_effect = error
        with pytest.raises(JiraClientError, match="get_project failed") as info:
            client.get_project("GONE")
        assert info.value.__cause__ is error


STORY_POINTS = {
    "id": "customfield_10016", "name": "Story Points", "custom": True,
    "schema": {"type": "number"}, "clauseNames": ["cf[10016]", "Story Points"],
}


class TestSearchIssues:
    def test_requires_jql(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="non-empty JQL"):
            client.search_issues("")

    def test_maps_issues(self):
        client = make_client()
        client._client.enhanced_jql.return_value = {"issues": [{"key": "ENG-1", "fields": {"summary": "x"}}], "isLast": True}
        issues = client.search_issues("project = ENG")
        assert issues[0].key == "ENG-1"

    def test_http_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.enhanced_jql.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="search_issues failed"):
            client.search_issues("project = ENG")

    def test_pages_with_next_page_token_and_truncates(self):
        client = make_client()
        client._client.enhanced_jql.side_effect = [
            {"issues": [{"key": f"ENG-{i}", "fields": {"summary": "x"}} for i in range(1, 4)],
             "nextPageToken": "tok2", "isLast": False},
            {"issues": [{"key": f"ENG-{i}", "fields": {"summary": "x"}} for i in range(4, 7)],
             "isLast": True},
        ]
        issues = client.search_issues("project = ENG", max_results=5)
        assert [i.key for i in issues] == [f"ENG-{i}" for i in range(1, 6)]
        calls = client._client.enhanced_jql.call_args_list
        assert calls[0].kwargs == {"nextPageToken": None, "limit": 5, "fields": list(SEARCH_FIELDS)}
        assert calls[1].kwargs == {"nextPageToken": "tok2", "limit": 2, "fields": list(SEARCH_FIELDS)}

    def test_fields_resolve_once_and_every_page_passes_them(self):
        client = make_client()
        client._client.get_all_fields.return_value = [STORY_POINTS]
        client._client.enhanced_jql.side_effect = [
            {"issues": [{"key": "ENG-1", "fields": {"customfield_10016": 3}}],
             "nextPageToken": "tok2", "isLast": False},
            {"issues": [{"key": "ENG-2", "fields": {"customfield_10016": 5}}], "isLast": True},
        ]
        issues = client.search_issues("project = ENG", max_results=5, fields=["Story Points"])
        assert [i.extra_fields for i in issues] == [{"Story Points": 3}, {"Story Points": 5}]
        client._client.get_all_fields.assert_called_once()
        expected = [*SEARCH_FIELDS, "customfield_10016"]
        assert [c.kwargs["fields"] for c in client._client.enhanced_jql.call_args_list] == [expected, expected]

    def test_unknown_field_raises_unwrapped(self):
        client = make_client()
        client._client.get_all_fields.return_value = [STORY_POINTS]
        with pytest.raises(JiraClientError) as excinfo:
            client.search_issues("project = ENG", fields=["Nope"])
        assert "jira_list_fields" in str(excinfo.value)
        assert "search_issues failed" not in str(excinfo.value)
        client._client.enhanced_jql.assert_not_called()


def _page(start: int, count: int, token: str | None) -> dict:
    page: dict = {
        "issues": [{"key": f"ENG-{i}", "fields": {"summary": "x"}} for i in range(start, start + count)],
        "isLast": token is None,
    }
    if token:
        page["nextPageToken"] = token
    return page


class TestExportIssues:
    def test_export_issues_pages_until_the_last_page(self):
        client = make_client()
        client._client.get_all_fields.return_value = [STORY_POINTS]
        client._client.enhanced_jql.side_effect = [_page(1, 100, "t2"), _page(101, 100, "t3"), _page(201, 5, None)]

        issues = client.export_issues("project = ENG", ["Story Points"])

        assert [i.key for i in issues][:2] == ["ENG-1", "ENG-2"]
        assert len(issues) == 205
        calls = client._client.enhanced_jql.call_args_list
        assert [c.kwargs["nextPageToken"] for c in calls] == [None, "t2", "t3"]
        assert {c.kwargs["limit"] for c in calls} == {100}
        assert all("customfield_10016" in c.kwargs["fields"] for c in calls)

    def test_export_issues_raises_past_the_limit_without_reading_further(self):
        client = make_client()
        client._client.enhanced_jql.side_effect = [_page(1, 100, "t2"), _page(101, 100, "t3"), _page(201, 100, None)]

        with pytest.raises(JiraClientError, match="More than 150 issues match this JQL"):
            client.export_issues("project = ENG", max_issues=150)

        assert client._client.enhanced_jql.call_count == 2

    def test_export_issues_rejects_empty_jql(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="export_issues requires a non-empty JQL"):
            client.export_issues("")
        client._client.enhanced_jql.assert_not_called()


class TestSearchIssuesPage:
    def test_requires_jql(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="non-empty JQL"):
            client.search_issues_page("")

    def test_one_request_and_token_returned(self):
        client = make_client()
        client._client.enhanced_jql.return_value = {
            "issues": [{"key": "ENG-1", "fields": {"summary": "x"}}],
            "nextPageToken": "tok2", "isLast": False,
        }
        issues, token = client.search_issues_page("project = ENG", 7, "tok1")
        assert [i.key for i in issues] == ["ENG-1"]
        assert token == "tok2"
        client._client.enhanced_jql.assert_called_once_with(
            "project = ENG", nextPageToken="tok1", limit=7, fields=list(SEARCH_FIELDS)
        )

    def test_extra_fields_appended_without_repeating_search_fields(self):
        client = make_client()
        client._client.enhanced_jql.return_value = {
            "issues": [{"key": "ENG-1", "fields": {"summary": "x", "customfield_10016": 8}}],
            "isLast": True,
        }
        extra = [
            JiraField("customfield_10016", "Story Points", True, "number"),
            JiraField("summary", "Summary", False, "string"),
        ]
        issues, _ = client.search_issues_page("project = ENG", extra=extra)
        _, kwargs = client._client.enhanced_jql.call_args
        assert kwargs["fields"] == [*SEARCH_FIELDS, "customfield_10016"]
        assert issues[0].extra_fields == {"Story Points": 8, "Summary": "x"}

    def test_no_extra_leaves_extra_fields_none(self):
        client = make_client()
        client._client.enhanced_jql.return_value = {"issues": [{"key": "ENG-1", "fields": {}}], "isLast": True}
        issues, _ = client.search_issues_page("project = ENG")
        assert issues[0].extra_fields is None

    def test_extra_values_without_mentions_never_look_up_users(self, monkeypatch):
        calls = fake_bulk(monkeypatch, {})
        client = make_client()
        client._client.enhanced_jql.return_value = {
            "issues": [{"key": "ENG-1", "fields": {"customfield_10016": 8}}], "isLast": True,
        }
        client.search_issues_page(
            "project = ENG", extra=[JiraField("customfield_10016", "Story Points", True, "number")]
        )
        assert calls == []

    def test_is_last_gives_no_token(self):
        client = make_client()
        client._client.enhanced_jql.return_value = {
            "issues": [], "nextPageToken": "stale", "isLast": True,
        }
        _, token = client.search_issues_page("project = ENG")
        assert token is None

    def test_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.enhanced_jql.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="search_issues_page failed"):
            client.search_issues_page("project = ENG")


class TestGetIssue:
    def test_requires_issue_key(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="requires an issue key"):
            client.get_issue("")

    def test_fetches_with_description(self):
        client = make_client()
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"summary": "x", "description": "d"}}
        issue = client.get_issue("ENG-1")
        assert issue.description == "d"

    def test_extra_fields_set_when_asked(self):
        client = make_client()
        client._client.get_all_fields.return_value = [STORY_POINTS]
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"customfield_10016": 5}}
        issue = client.get_issue("ENG-1", ["Story Points"])
        assert issue.extra_fields == {"Story Points": 5}

    def test_extra_fields_none_by_default(self):
        client = make_client()
        client._client.issue.return_value = {"key": "ENG-1", "fields": {}}
        assert client.get_issue("ENG-1").extra_fields is None
        client._client.get_all_fields.assert_not_called()

    def test_extra_fields_never_in_asdict(self):
        client = make_client()
        client._client.get_all_fields.return_value = [STORY_POINTS]
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"customfield_10016": 5}}
        issue = client.get_issue("ENG-1", ["Story Points"])
        assert "extra_fields" not in asdict(issue)

    def test_rich_text_extra_field_resolves_mentions_once(self, monkeypatch):
        calls = fake_bulk(monkeypatch, {JANE_ID: "Jane Doe"})
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10050", "name": "Notes", "custom": True, "schema": {"type": "string"}},
        ]
        client._client.issue.return_value = {
            "key": "ENG-1", "fields": {"customfield_10050": adf_doc(mention_node(JANE_ID))},
        }
        issue = client.get_issue("ENG-1", ["Notes"])
        assert calls == [[JANE_ID]]
        assert issue.extra_fields == {"Notes": f"@[Jane Doe]({JANE_ID})"}


class TestGetIssueMentions:
    def test_one_bulk_call_and_name_rendered(self, monkeypatch):
        calls = fake_bulk(monkeypatch, {JANE_ID: "Jane Doe"})
        client = make_client()
        client._client.issue.return_value = {
            "key": "ENG-1",
            "fields": {"description": adf_doc(mention_node(JANE_ID), mention_node(JANE_ID))},
        }
        issue = client.get_issue("ENG-1")
        assert calls == [[JANE_ID]]
        assert f"@[Jane Doe]({JANE_ID})" in issue.description

    def test_no_lookup_without_mentions(self, monkeypatch):
        calls = fake_bulk(monkeypatch, {})
        client = make_client()
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"description": adf_doc()}}
        client.get_issue("ENG-1")
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"description": "plain"}}
        client.get_issue("ENG-1")
        assert calls == []

    def test_comments_share_one_bulk_call(self, monkeypatch):
        calls = fake_bulk(monkeypatch, {JANE_ID: "Jane Doe", JOHN_ID: "John Roe"})
        client = make_client()
        client._client.issue.return_value = {"fields": {"comment": {"comments": [
            {"id": "1", "body": adf_doc(mention_node(JANE_ID))},
            {"id": "2", "body": adf_doc(mention_node(JOHN_ID), mention_node(JANE_ID))},
            {"id": "3", "body": "plain"},
        ]}}}
        comments = client.get_issue_comments("ENG-1")
        assert calls == [[JANE_ID, JOHN_ID]]
        assert comments[0].body == f"@[Jane Doe]({JANE_ID})"
        assert JOHN_ID in comments[1].body

    def test_comments_without_mentions_make_no_call(self, monkeypatch):
        calls = fake_bulk(monkeypatch, {})
        client = make_client()
        client._client.issue.return_value = {"fields": {"comment": {"comments": [{"id": "1", "body": "hi"}]}}}
        client.get_issue_comments("ENG-1")
        assert calls == []


class TestUserLookups:
    def test_resolve_user_names_falls_back_when_fetch_fails(self, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError("403")

        monkeypatch.setattr("privacyfence.atlassian_users.fetch_users_bulk", boom)
        assert make_client().resolve_user_names([JANE_ID]) == {}

    def test_find_users_blank_query(self):
        with pytest.raises(JiraClientError, match="non-empty query"):
            make_client().find_users("  ")

    @pytest.mark.parametrize("requested,expected", [(0, 1), (500, 50), (7, 7)])
    def test_find_users_clamps_max_results(self, monkeypatch, requested, expected):
        seen = []
        monkeypatch.setattr(
            "privacyfence.atlassian_users.search_users",
            lambda session, cloud_id, query, n: seen.append(n) or [],
        )
        make_client().find_users("jane", requested)
        assert seen == [expected]

    def test_find_users_remembers_results(self, monkeypatch):
        monkeypatch.setattr(
            "privacyfence.atlassian_users.search_users",
            lambda *a: [AtlassianUser(JANE_ID, "Jane Doe")],
        )
        calls = fake_bulk(monkeypatch, {})
        client = make_client()
        users = client.find_users("jane")
        assert users[0].account_id == JANE_ID
        assert client.resolve_user_names([JANE_ID]) == {JANE_ID: "Jane Doe"}
        assert calls == []

    def test_find_users_failure_wrapped(self, monkeypatch):
        def boom(*a):
            raise RuntimeError("nope")

        monkeypatch.setattr("privacyfence.atlassian_users.search_users", boom)
        with pytest.raises(JiraClientError, match="find_users failed: nope"):
            make_client().find_users("jane")

    def test_find_users_error_text_omits_the_query(self, monkeypatch):
        def boom(*a):
            raise RuntimeError("400 for url: https://x/user/search?query=jane%40example.com")

        monkeypatch.setattr("privacyfence.atlassian_users.search_users", boom)
        with pytest.raises(JiraClientError) as err:
            make_client().find_users("jane@example.com")
        assert "jane" not in str(err.value)

    def test_refresh_user_cache_returns_count(self, monkeypatch):
        fake_bulk(monkeypatch, {JANE_ID: "Jane Doe"})
        client = make_client()
        client.resolve_user_names([JANE_ID])
        assert client.refresh_user_cache() == 1

    def test_refresh_user_cache_maps_error(self, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError("down")

        client = make_client()
        client._users.remember([AtlassianUser(JANE_ID, "Jane Doe")])
        monkeypatch.setattr("privacyfence.atlassian_users.fetch_users_bulk", boom)
        with pytest.raises(JiraClientError, match="refresh failed"):
            client.refresh_user_cache()

    def test_fetch_users_bulk_refreshes_and_retries_on_401(self, monkeypatch):
        client = make_client()
        monkeypatch.setattr(client, "_try_refresh", lambda: True)
        calls = {"n": 0}

        def fetch(session, cloud_id, ids):
            calls["n"] += 1
            if calls["n"] == 1:
                raise unauthorized_error()
            return [AtlassianUser(JANE_ID, "Jane Doe")]

        monkeypatch.setattr("privacyfence.atlassian_users.fetch_users_bulk", fetch)
        assert client._fetch_users_bulk([JANE_ID])[0].display_name == "Jane Doe"
        assert calls["n"] == 2


class TestGetIssueComments:
    def test_requires_issue_key(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="requires an issue key"):
            client.get_issue_comments("")

    def test_maps_comments(self):
        client = make_client()
        client._client.issue.return_value = {
            "fields": {"comment": {"comments": [{"id": "c1", "body": "hi", "author": {"displayName": "Jane"}}]}}
        }
        comments = client.get_issue_comments("ENG-1")
        assert comments[0].body == "hi"


class TestCreateIssue:
    def test_requires_project_key_and_summary(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="requires project_key and summary"):
            client.create_issue("", "summary")
        with pytest.raises(JiraClientError, match="requires project_key and summary"):
            client.create_issue("ENG", "")

    def test_builds_fields_and_refetches_created_issue(self):
        client = make_client()
        client._client.create_issue.return_value = {"key": "ENG-99"}
        client._client.issue.return_value = {"key": "ENG-99", "fields": {"summary": "New issue"}}

        issue = client.create_issue(
            "ENG", "New issue", issue_type="Story", description="desc", priority="High",
            assignee_account_id="acc1", labels=["urgent"],
        )

        fields = client._client.create_issue.call_args.kwargs["fields"]
        assert fields["project"] == {"key": "ENG"}
        assert fields["issuetype"] == {"name": "Story"}
        assert fields["priority"] == {"name": "High"}
        assert fields["assignee"] == {"accountId": "acc1"}
        assert fields["labels"] == ["urgent"]
        assert fields["description"] == _text_to_adf("desc")
        assert issue.key == "ENG-99"

    def test_mention_names_reach_the_description_adf(self):
        client = make_client()
        client._client.create_issue.return_value = {"key": "ENG-99"}
        client._client.issue.return_value = {"key": "ENG-99", "fields": {"summary": "x"}}

        client.create_issue(
            "ENG", "x", description="@[Fake](557058:abcdefgh)",
            mention_names={"557058:abcdefgh": "Real"},
        )

        fields = client._client.create_issue.call_args.kwargs["fields"]
        assert fields["description"]["content"][0]["content"][0]["attrs"]["text"] == "@Real"

    def test_optional_fields_omitted_when_not_given(self):
        client = make_client()
        client._client.create_issue.return_value = {"key": "ENG-99"}
        client._client.issue.return_value = {"key": "ENG-99", "fields": {}}

        client.create_issue("ENG", "New issue")

        fields = client._client.create_issue.call_args.kwargs["fields"]
        assert "description" not in fields
        assert "priority" not in fields
        assert "assignee" not in fields
        assert "labels" not in fields
        assert "parent" not in fields

    def test_sends_parent_key_as_a_key_object(self):
        client = make_client()
        client._client.create_issue.return_value = {"key": "ENG-99"}
        client._client.issue.return_value = {"key": "ENG-99", "fields": {}}

        client.create_issue("ENG", "New issue", parent_key="ENG-7")

        fields = client._client.create_issue.call_args.kwargs["fields"]
        assert fields["parent"] == {"key": "ENG-7"}

    def test_create_error_names_the_failing_field(self):
        """Jira's 400 "data was not an object" names no field in the library's text; the
        field comes from the response body."""
        client = make_client()
        client._client.create_issue.side_effect = requests.HTTPError(
            "data was not an object", response=_error_response({"parent": "data was not an object"}),
        )
        with pytest.raises(JiraClientError, match="parent: data was not an object"):
            client.create_issue("ENG", "x", parent_key="ENG-7")

    def test_http_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.create_issue.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="create_issue failed"):
            client.create_issue("ENG", "New issue")


class TestAddComment:
    def test_requires_issue_key_and_body(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="requires issue_key and body"):
            client.add_comment("", "body")
        with pytest.raises(JiraClientError, match="requires issue_key and body"):
            client.add_comment("ENG-1", "")

    def test_sends_adf_body(self):
        client = make_client()
        client._client.issue_add_comment.return_value = {"id": "c1", "body": "hi"}
        client.add_comment("ENG-1", "hi")
        args = client._client.issue_add_comment.call_args.args
        assert args == ("ENG-1", _text_to_adf("hi"))

    def test_mention_names_reach_the_comment_adf(self):
        client = make_client()
        client._client.issue_add_comment.return_value = {"id": "c1", "body": "hi"}
        client.add_comment("ENG-1", "@[Fake](557058:abcdefgh)", {"557058:abcdefgh": "Real"})
        adf = client._client.issue_add_comment.call_args.args[1]
        assert adf["content"][0]["content"][0]["attrs"]["text"] == "@Real"


class TestUpdateIssue:
    def test_requires_issue_key_and_fields(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="requires issue_key and fields"):
            client.update_issue("", {"summary": "x"})
        with pytest.raises(JiraClientError, match="requires issue_key and fields"):
            client.update_issue("ENG-1", {})

    def test_updates_then_refetches(self):
        client = make_client()
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"summary": "Updated"}}
        issue = client.update_issue("ENG-1", {"summary": "Updated"})
        client._client.update_issue_field.assert_called_once_with("ENG-1", {"summary": "Updated"})
        assert issue.summary == "Updated"

    def test_http_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.update_issue_field.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="update_issue"):
            client.update_issue("ENG-1", {"summary": "x"})

    def test_update_error_names_the_failing_field(self):
        """Jira's 400 "data was not an object" names no field in the library's text; the
        field comes from the response body."""
        client = make_client()
        client._client.update_issue_field.side_effect = requests.HTTPError(
            "data was not an object", response=_error_response({"parent": "data was not an object"}),
        )
        with pytest.raises(JiraClientError, match="parent: data was not an object"):
            client.update_issue("ENG-1", {"parent": "ENG-7"})

    def _refuse(self, client, errors, **extra):
        err = requests.HTTPError("x", response=_error_response(errors, **extra))
        client._client.update_issue_field.side_effect = err
        with pytest.raises(JiraClientError) as info:
            client.update_issue("ENG-1", {"x": "y"})
        return info.value, err

    def test_refused_field_is_named_by_name_and_id(self):
        client = make_client()
        client._field_cache = [{"id": "customfield_10043", "name": "User story"}]
        exc, err = self._refuse(
            client, {"customfield_10043": "Operation value must be an Atlassian Document"}
        )
        assert isinstance(exc, JiraFieldProblemError)
        assert exc.public_text == (
            "Jira refused the value for User story (customfield_10043). Check each field's type "
            "with jira_list_fields: a Paragraph (multi-line text) field takes plain text, a select "
            "list takes an option's name, and a user field takes an account id from jira_find_users."
        )
        assert "Operation value" not in exc.public_text
        assert "Operation value" in str(exc)
        assert exc.__cause__ is err
        client._client.get_all_fields.assert_not_called()

    def test_refused_unknown_key_is_named_by_key_and_odd_key_dropped(self):
        client = make_client()
        exc, _ = self._refuse(client, {"summary": "x", "bad key!": "y"})
        assert isinstance(exc, JiraFieldProblemError)
        assert "refused the value for summary." in exc.public_text
        assert "bad key" not in exc.public_text
        client._client.get_all_fields.assert_not_called()

    @pytest.mark.parametrize("key,kept", [
        ("a", True), ("a" + "b" * 63, True),
        ("a" + "b" * 64, False), ("9abc", False), ("_abc", False),
        ("summary\n", False), ("sum-mary", False),
    ])
    def test_refused_key_charset(self, key, kept):
        client = make_client()
        exc, _ = self._refuse(client, {key: "y"})
        if kept:
            assert isinstance(exc, JiraFieldProblemError)
            assert f"refused the value for {key}." in exc.public_text
        else:
            assert type(exc) is JiraClientError

    def test_all_keys_dropped_stays_plain(self):
        client = make_client()
        exc, _ = self._refuse(client, {"bad key!": "y", "9x": "z"})
        assert type(exc) is JiraClientError
        assert "bad key!: y" in str(exc)

    def test_message_keys_are_dropped(self):
        client = make_client()
        exc, _ = self._refuse(client, {"message": "m", "errorMessages": "e"})
        assert type(exc) is JiraClientError

    def test_non_dict_body_stays_plain(self):
        client = make_client()
        client._client.update_issue_field.side_effect = requests.HTTPError(
            "x", response=SimpleNamespace(json=lambda: ["x"])
        )
        with pytest.raises(JiraClientError) as info:
            client.update_issue("ENG-1", {"x": "y"})
        assert type(info.value) is JiraClientError

    def test_error_without_field_errors_stays_plain(self):
        client = make_client()
        exc, _ = self._refuse(client, {}, messages=["Oops"])
        assert type(exc) is JiraClientError

    def test_refused_labels_capped_at_twenty_in_order(self):
        client = make_client()
        exc, _ = self._refuse(client, {f"f{i}": "x" for i in range(25)})
        assert ", ".join(f"f{i}" for i in range(20)) + "." in exc.public_text
        assert "f20" not in exc.public_text

    def test_cap_applies_after_dropping(self):
        client = make_client()
        errors = {"bad key!": "x"} | {f"f{i}": "x" for i in range(21)}
        exc, _ = self._refuse(client, errors)
        assert "f19" in exc.public_text
        assert "f20" not in exc.public_text

    def test_refused_field_name_cut_at_80_characters(self):
        client = make_client()
        client._field_cache = [{"id": "customfield_1", "name": "N" * 100}]
        exc, _ = self._refuse(client, {"customfield_1": "x"})
        assert f"for {'N' * 80} (customfield_1)." in exc.public_text

    def test_cached_field_without_name_falls_back_to_key(self):
        client = make_client()
        client._field_cache = [{"id": "customfield_1"}]
        exc, _ = self._refuse(client, {"customfield_1": "x"})
        assert "refused the value for customfield_1 (customfield_1)." in exc.public_text


def _error_response(errors, messages=()):
    return SimpleNamespace(json=lambda: {"errorMessages": list(messages), "errors": errors})


class TestApiErrorText:
    def test_messages_and_field_errors_are_joined(self):
        exc = requests.HTTPError("x", response=_error_response({"parent": "bad"}, ["Oops"]))
        assert _api_error_text(exc) == "Oops; parent: bad"

    def test_text_is_cut_at_600_characters(self):
        exc = requests.HTTPError("x", response=_error_response({"f": "y" * 900}))
        assert len(_api_error_text(exc)) == 600

    def test_unreadable_json_falls_back(self):
        def boom():
            raise ValueError("no json")
        exc = requests.HTTPError("plain", response=SimpleNamespace(json=boom))
        assert _api_error_text(exc) == "plain"

    def test_no_response_falls_back(self):
        assert _api_error_text(RuntimeError("plain")) == "plain"

    def test_non_dict_body_falls_back(self):
        exc = requests.HTTPError("plain", response=SimpleNamespace(json=lambda: ["x"]))
        assert _api_error_text(exc) == "plain"

    def test_errors_that_is_not_a_dict_is_ignored(self):
        body = {"errorMessages": ["Oops"], "errors": ["x"]}
        exc = requests.HTTPError("plain", response=SimpleNamespace(json=lambda: body))
        assert _api_error_text(exc) == "Oops"

    def test_non_string_or_empty_messages_are_skipped(self):
        body = {"errorMessages": [1, "", "Oops"], "errors": {}}
        exc = requests.HTTPError("plain", response=SimpleNamespace(json=lambda: body))
        assert _api_error_text(exc) == "Oops"

    def test_empty_result_falls_back(self):
        body = {"errorMessages": "not a list", "errors": {}}
        exc = requests.HTTPError("plain", response=SimpleNamespace(json=lambda: body))
        assert _api_error_text(exc) == "plain"


# ---------------------------------------------------------------------------- #
# resolve_custom_field / _get_field_descriptor: display-name -> id + value shaping
# ---------------------------------------------------------------------------- #

class TestResolveCustomField:
    def test_resolves_id_and_passes_plain_value_through_for_non_option_schema(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10016", "name": "Story Points", "schema": {"type": "number"}},
        ]
        field_id, value = client.resolve_custom_field("Story Points", 5)
        assert field_id == "customfield_10016"
        assert value == 5

    def test_option_schema_wraps_value_in_value_dict(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10020", "name": "Release Track", "schema": {"type": "option"}},
        ]
        field_id, value = client.resolve_custom_field("Release Track", "Beta")
        assert field_id == "customfield_10020"
        assert value == {"value": "Beta"}

    def test_array_of_option_schema_wraps_each_value(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10030", "name": "Components", "schema": {"type": "array", "items": "option"}},
        ]
        field_id, value = client.resolve_custom_field("Components", ["Backend", "Frontend"])
        assert field_id == "customfield_10030"
        assert value == [{"value": "Backend"}, {"value": "Frontend"}]

    def test_array_of_option_schema_wraps_single_scalar_into_a_list(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10030", "name": "Components", "schema": {"type": "array", "items": "option"}},
        ]
        _field_id, value = client.resolve_custom_field("Components", "Backend")
        assert value == [{"value": "Backend"}]

    def test_generic_array_schema_wraps_scalar_but_not_list(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10040", "name": "Tags", "schema": {"type": "array", "items": "string"}},
        ]
        _field_id, scalar_value = client.resolve_custom_field("Tags", "one")
        assert scalar_value == ["one"]
        _field_id, list_value = client.resolve_custom_field("Tags", ["one", "two"])
        assert list_value == ["one", "two"]

    def test_lookup_is_case_insensitive(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10016", "name": "Story Points", "schema": {"type": "number"}},
        ]
        field_id, _value = client.resolve_custom_field("story points", 3)
        assert field_id == "customfield_10016"

    def test_field_list_fetched_only_once_across_calls(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10016", "name": "Story Points", "schema": {"type": "number"}},
        ]
        client.resolve_custom_field("Story Points", 1)
        client.resolve_custom_field("Story Points", 2)
        client._client.get_all_fields.assert_called_once()

    @pytest.mark.parametrize("schema,kind", [
        ({"type": "user"}, "user"),
        ({"type": "array", "items": "user"}, "user_list"),
        ({"type": "array", "items": "option"}, "other"),
        ({"type": "option"}, "other"),
        (None, "other"),
    ])
    def test_custom_field_kind(self, schema, kind):
        client = make_client()
        field = {"id": "customfield_1", "name": "Person"}
        if schema is not None:
            field["schema"] = schema
        client._client.get_all_fields.return_value = [field]
        assert client.custom_field_kind("Person") == kind

    @pytest.mark.parametrize("field", [
        {"id": "customfield_1", "name": "X", "schema": {"type": "issuelink", "system": "parent"}},
        {"id": "customfield_1", "name": "X",
         "schema": {"type": "any", "custom": "com.pyxis.greenhopper.jira:gh-epic-link"}},
        {"id": "customfield_1", "name": "X",
         "schema": {"type": "any", "custom": "com.atlassian.jpo:jpo-custom-field-parent"}},
        {"id": "parent", "name": "Parent"},
    ])
    def test_parent_fields_are_parent_kind(self, field):
        client = make_client()
        client._client.get_all_fields.return_value = [field]
        assert client.custom_field_kind(field["name"]) == "parent"

    def test_textarea_plain_text_becomes_adf_paragraphs(self):
        client = make_client()
        client._client.get_all_fields.return_value = [{
            "id": "customfield_10043", "name": "User story",
            "schema": {"type": "string", "custom": TEXTAREA},
        }]
        field_id, value = client.resolve_custom_field("User story", "As a user\nI want")
        assert field_id == "customfield_10043"
        assert value == _text_to_adf("As a user\nI want", line_paragraphs=True)
        assert len(value["content"]) == 2

    def test_textarea_adf_value_passes_through(self):
        client = make_client()
        client._client.get_all_fields.return_value = [{
            "id": "customfield_10043", "name": "User story",
            "schema": {"type": "string", "custom": TEXTAREA},
        }]
        doc = _text_to_adf("x")
        assert client.resolve_custom_field("User story", doc)[1] is doc

    def test_single_line_text_field_string_is_unchanged(self):
        client = make_client()
        client._client.get_all_fields.return_value = [{
            "id": "customfield_10044", "name": "Label",
            "schema": {"type": "string",
                       "custom": "com.atlassian.jira.plugin.system.customfieldtypes:textfield"},
        }]
        assert client.resolve_custom_field("Label", "a\nb") == ("customfield_10044", "a\nb")

    def test_lookup_by_field_id(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10016", "name": "Story Points", "schema": {"type": "number"}},
        ]
        assert client.resolve_custom_field("customfield_10016", 3) == ("customfield_10016", 3)

    def test_lookup_by_id_strips_whitespace(self):
        client = make_client()
        client._client.get_all_fields.return_value = [{"id": "customfield_10016", "name": "SP"}]
        assert client.resolve_custom_field("  customfield_10016 ", 3)[0] == "customfield_10016"

    def test_id_match_is_case_sensitive(self):
        client = make_client()
        client._client.get_all_fields.return_value = [{"id": "customfield_10043", "name": "SP"}]
        with pytest.raises(JiraFieldProblemError):
            client.resolve_custom_field("CUSTOMFIELD_10043", 3)

    def test_field_id_beats_a_field_named_like_it(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_1", "name": "Alpha"},
            {"id": "customfield_2", "name": "customfield_1"},
        ]
        assert client.resolve_custom_field("customfield_1", "x")[0] == "customfield_1"

    @pytest.mark.parametrize("field,ref,kind", [
        ({"id": "customfield_10014", "name": "Epic Link",
          "schema": {"type": "any", "custom": "com.pyxis.greenhopper.jira:gh-epic-link"}},
         "customfield_10014", "parent"),
        ({"id": "customfield_5", "name": "Owner", "schema": {"type": "user"}},
         "customfield_5", "user"),
        ({"id": "parent", "name": "Parent"}, "parent", "parent"),
    ])
    def test_custom_field_kind_by_field_id(self, field, ref, kind):
        client = make_client()
        client._client.get_all_fields.return_value = [field]
        assert client.custom_field_kind(ref) == kind

    def test_custom_field_name_by_id_and_by_name(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10043", "name": "User story"},
            {"id": "customfield_7"},
        ]
        assert client.custom_field_name("customfield_10043") == "User story"
        assert client.custom_field_name("user story") == "User story"
        assert client.custom_field_name("customfield_7") == "customfield_7"

    def test_lookup_errors_carry_public_text(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_1", "name": "Team"}, {"id": "customfield_2", "name": "Team"},
        ]
        with pytest.raises(JiraFieldProblemError) as none:
            client.resolve_custom_field("Nope", 1)
        assert none.value.public_text == str(none.value) == (
            "no Jira field named 'Nope'; jira_list_fields lists the field names and ids"
        )
        with pytest.raises(JiraFieldProblemError) as many:
            client.resolve_custom_field("Team", 1)
        assert many.value.public_text == str(many.value)
        assert many.value.public_text.endswith("pass one of these ids instead")
        assert isinstance(many.value, JiraClientError)

    def test_unknown_field_name_raises(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10016", "name": "Story Points", "schema": {"type": "number"}},
        ]
        with pytest.raises(JiraClientError, match="no Jira field named 'Not A Real Field'; jira_list_fields"):
            client.resolve_custom_field("Not A Real Field", 1)

    def test_ambiguous_field_name_raises(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "customfield_10016", "name": "Team", "schema": {"type": "string"}},
            {"id": "customfield_10099", "name": "Team", "schema": {"type": "string"}},
        ]
        with pytest.raises(JiraClientError, match="multiple Jira fields are named.*pass one of these ids instead"):
            client.resolve_custom_field("Team", "Platform")

    def test_field_list_fetch_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.get_all_fields.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="failed to list Jira fields"):
            client.resolve_custom_field("Story Points", 1)


# ---------------------------------------------------------------------------- #
# get_transitions / transition_issue
# ---------------------------------------------------------------------------- #

class TestGetTransitions:
    def test_requires_issue_key(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="requires an issue key"):
            client.get_transitions("")

    def test_maps_transitions(self):
        client = make_client()
        client._client.get_issue_transitions.return_value = [
            {"id": 11, "name": "Start Progress", "to": "In Progress"},
            {"id": 21, "name": "Done", "to": "Done"},
        ]
        transitions = client.get_transitions("ENG-1")
        assert transitions == [
            JiraTransition(id="11", name="Start Progress", to_status="In Progress"),
            JiraTransition(id="21", name="Done", to_status="Done"),
        ]

    def test_http_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.get_issue_transitions.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="get_transitions\\(.*\\) failed"):
            client.get_transitions("ENG-1")


class TestTransitionIssue:
    def test_requires_issue_key_and_transition_name(self):
        client = make_client()
        with pytest.raises(JiraClientError, match="requires issue_key and transition_name"):
            client.transition_issue("", "Done")
        with pytest.raises(JiraClientError, match="requires issue_key and transition_name"):
            client.transition_issue("ENG-1", "")

    def test_transitions_by_id_and_refetches(self):
        client = make_client()
        client._client.get_issue_transitions.return_value = [
            {"id": 21, "name": "Done", "to": "Done"},
        ]
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"summary": "x", "status": {"name": "Done"}}}

        issue = client.transition_issue("ENG-1", "Done")

        client._client.set_issue_status_by_transition_id.assert_called_once_with("ENG-1", "21")
        assert issue.status == "Done"

    def test_transition_name_lookup_is_case_insensitive(self):
        client = make_client()
        client._client.get_issue_transitions.return_value = [
            {"id": 21, "name": "Done", "to": "Done"},
        ]
        client._client.issue.return_value = {"key": "ENG-1", "fields": {}}

        client.transition_issue("ENG-1", "done")

        client._client.set_issue_status_by_transition_id.assert_called_once_with("ENG-1", "21")

    def test_invalid_transition_name_raises_with_available_list(self):
        client = make_client()
        client._client.get_issue_transitions.return_value = [
            {"id": 11, "name": "Start Progress", "to": "In Progress"},
            {"id": 21, "name": "Done", "to": "Done"},
        ]
        with pytest.raises(JiraClientError, match="Available: Start Progress, Done"):
            client.transition_issue("ENG-1", "Cancelled")

    def test_transition_api_error_becomes_jira_client_error(self):
        client = make_client()
        client._client.get_issue_transitions.return_value = [{"id": 21, "name": "Done", "to": "Done"}]
        client._client.set_issue_status_by_transition_id.side_effect = RuntimeError("boom")
        with pytest.raises(JiraClientError, match="transition_issue\\(.*\\) failed"):
            client.transition_issue("ENG-1", "Done")


class TestLiveFixtureParsing:
    """Replays fixtures recorded from a real, [QATEST]-tagged seed issue by
    scripts/qa_fixture_recorder.py --record jira -- real API shape, not
    hand-authored, with identity fields already redacted. Skipped (not
    failed) until that fixture exists; see tests/fixtures/live/README.md and
    docs/testing-policy.md. Re-record via that
    script if this ever starts failing after a genuine Jira API change.
    """

    def _load(self, name: str) -> dict:
        path = LIVE_FIXTURES_DIR / name
        if not path.exists():
            pytest.skip(
                f"{path} not recorded yet -- run "
                "`python3 scripts/qa_fixture_recorder.py --record jira` locally first"
            )
        return json.loads(path.read_text(encoding="utf-8"))

    def test_get_issue_fixture_still_parses(self):
        client = make_client()
        raw = self._load("get_issue.json")
        issue = client._parse_issue(raw, include_description=True)
        assert issue.key and issue.summary and issue.status

    def test_list_projects_fixture_still_parses(self):
        client = make_client()
        raw = self._load("list_projects.json")
        projects = [client._parse_project(p) for p in raw]
        assert projects, "recorded list_projects.json has no results"
        assert all(p.key and p.name for p in projects)


# ---------------------------------------------------------------------------- #
# Extra fields: value simplification, field lookup
# ---------------------------------------------------------------------------- #

class TestSimplifyFieldValue:
    def test_scalars_unchanged(self):
        for v in (None, "a", 3, 1.5, True):
            assert simplify_field_value(v) == v

    def test_list_item_by_item(self):
        assert simplify_field_value([{"value": "A"}, 2, {"name": "B"}]) == ["A", 2, "B"]

    def test_adf_with_mention(self):
        # ACCOUNT_ID_RE needs at least 10 characters, so "a1" would not count as a mention id.
        doc = adf_doc(mention_node(JANE_ID, "@Ann"))
        assert simplify_field_value(doc, {JANE_ID: "Ann"}) == f"@[Ann]({JANE_ID})"

    def test_person_is_display_name(self):
        assert simplify_field_value({"accountId": "a1", "displayName": "Ann", "emailAddress": "a@b.c"}) == "Ann"

    def test_person_email_display_name_masked(self):
        value = {"accountId": "abcd1234", "displayName": "ann@example.com"}
        assert simplify_field_value(value) == mask_emails("ann@example.com", "abcd1234")
        assert "@" not in simplify_field_value(value)

    def test_person_without_display_name(self):
        assert simplify_field_value({"accountId": "a1"}) == UNKNOWN_USER_LABEL

    def test_option(self):
        assert simplify_field_value({"id": "1", "value": "High"}) == "High"

    def test_cascading_select(self):
        assert simplify_field_value({"value": "A", "child": {"value": "B"}}) == "A > B"

    def test_option_holding_a_person(self):
        value = {"value": {"accountId": "a1", "displayName": "Ann", "emailAddress": "x@y.z"}}
        assert simplify_field_value(value) == "Ann"

    def test_named_object(self):
        assert simplify_field_value({"name": "Sprint 4", "id": 7}) == "Sprint 4"

    def test_sla_keeps_cycles(self):
        sla = {"id": "1", "name": "Time to resolution", "ongoingCycle": {"breached": False}, "_links": {"self": "u"}}
        assert simplify_field_value(sla) == {
            "id": "1", "name": "Time to resolution", "ongoingCycle": {"breached": False},
        }

    def test_issue_reference_is_its_key(self):
        assert simplify_field_value({"key": "ENG-2", "fields": {"summary": "x"}}) == "ENG-2"

    def test_generic_dict_drops_noise_at_any_depth(self):
        value = {
            "self": "u", "_links": {}, "avatarUrls": {}, "iconUrl": "i", "emailAddress": "e", "expand": "x",
            "keep": 1, "inner": {"self": "u", "avatarUrls": {}, "iconUrl": "i", "emailAddress": "e", "ok": 2},
        }
        assert simplify_field_value(value) == {"keep": 1, "inner": {"ok": 2}}

    def test_comment_container(self):
        value = {
            "comments": [{
                "self": "u", "id": "1",
                "author": {"accountId": "a1", "displayName": "Ann"},
                "body": {"type": "doc", "version": 1, "content": [
                    {"type": "paragraph", "content": [{"type": "text", "text": "hi"}]}]},
            }],
            "total": 1,
        }
        assert simplify_field_value(value) == {
            "comments": [{"id": "1", "author": "Ann", "body": "hi"}], "total": 1,
        }

    def test_issue_link(self):
        link = {"id": "1", "type": {"name": "Blocks"}, "outwardIssue": {"key": "ENG-2"}}
        assert simplify_field_value(link) == {"id": "1", "type": "Blocks", "outwardIssue": "ENG-2"}

    def test_other_types_become_strings(self):
        assert simplify_field_value(("a", "b")) == str(("a", "b"))


def fields_client(*raw_fields: dict) -> JiraClient:
    client = make_client()
    client._client.get_all_fields.return_value = list(raw_fields)
    return client


DUE_DATE = {"id": "duedate", "name": "Due date", "custom": False, "schema": {"type": "date"}, "clauseNames": ["due", "duedate"]}
ASSIGNEES = {"id": "customfield_10040", "name": "Reviewers", "custom": True, "schema": {"type": "array", "items": "user"}}
NO_SCHEMA = {"id": "customfield_10041", "name": "Legacy", "custom": True}


class TestListFields:
    def test_query_matches_name_or_id_ignoring_case(self):
        client = fields_client(STORY_POINTS, DUE_DATE)
        assert [f.id for f in client.list_fields("STORY")] == ["customfield_10016"]
        assert [f.id for f in client.list_fields("DueDate")] == ["duedate"]
        assert [f.id for f in client.list_fields(" Customfield_100 ")] == ["customfield_10016"]

    def test_custom_only(self):
        client = fields_client(STORY_POINTS, DUE_DATE)
        assert [f.id for f in client.list_fields(custom_only=True)] == ["customfield_10016"]

    def test_sorted_by_name(self):
        client = fields_client(STORY_POINTS, DUE_DATE, ASSIGNEES)
        assert [f.name for f in client.list_fields()] == ["Due date", "Reviewers", "Story Points"]

    def test_max_results_clamped(self):
        many = [{"id": f"customfield_{i}", "name": f"F{i:03d}", "custom": True} for i in range(250)]
        client = fields_client(*many)
        assert len(client.list_fields(max_results=0)) == 1
        assert len(client.list_fields(max_results=1000)) == 200
        assert len(client.list_fields()) == 50

    def test_type_strings(self):
        client = fields_client(STORY_POINTS, ASSIGNEES, NO_SCHEMA)
        types = {f.name: f.type for f in client.list_fields()}
        assert types == {"Story Points": "number", "Reviewers": "array of user", "Legacy": ""}

    def test_jql_names_from_clause_names(self):
        client = fields_client(STORY_POINTS, NO_SCHEMA)
        by_name = {f.name: f for f in client.list_fields()}
        assert by_name["Story Points"].jql_names == ["cf[10016]", "Story Points"]
        assert by_name["Legacy"].jql_names == []

    def test_field_list_fetched_once_across_calls(self):
        client = fields_client(STORY_POINTS, DUE_DATE)
        client.list_fields()
        client.resolve_fields(["Story Points"])
        client.list_fields("due")
        client._client.get_all_fields.assert_called_once()


class TestResolveFields:
    def test_by_name_ignoring_case(self):
        client = fields_client(STORY_POINTS)
        assert [f.id for f in client.resolve_fields(["story POINTS"])] == ["customfield_10016"]

    def test_by_exact_id(self):
        client = fields_client(STORY_POINTS, DUE_DATE)
        assert [f.id for f in client.resolve_fields(["duedate", "customfield_10016"])] == ["duedate", "customfield_10016"]

    def test_by_jql_id_either_case(self):
        client = fields_client(STORY_POINTS)
        assert client.resolve_fields(["cf[10016]"])[0].name == "Story Points"
        assert client.resolve_fields(["CF[10016]"])[0].name == "Story Points"

    def test_unknown_cf_id(self):
        client = fields_client(STORY_POINTS)
        with pytest.raises(JiraClientError) as excinfo:
            client.resolve_fields(["cf[999]"])
        assert str(excinfo.value) == "no Jira field with id 'cf[999]'; jira_list_fields lists the field names"

    def test_unknown_name(self):
        client = fields_client(STORY_POINTS)
        with pytest.raises(JiraClientError) as excinfo:
            client.resolve_fields(["Nope"])
        assert str(excinfo.value) == "no Jira field named 'Nope'; jira_list_fields lists the field names"

    def test_empty_ref(self):
        client = fields_client(STORY_POINTS)
        with pytest.raises(JiraClientError, match="field names must not be empty"):
            client.resolve_fields(["  "])

    def test_duplicates_removed_order_kept(self):
        client = fields_client(STORY_POINTS, DUE_DATE)
        refs = ["duedate", "Story Points", "Due date", "cf[10016]", "customfield_10016"]
        assert [f.id for f in client.resolve_fields(refs)] == ["duedate", "customfield_10016"]

    def test_same_named_fields_by_name_are_ambiguous(self):
        client = fields_client(
            {"id": "customfield_1", "name": "Sprint", "custom": True},
            {"id": "customfield_2", "name": "Sprint", "custom": True},
        )
        with pytest.raises(JiraClientError, match="customfield_1, customfield_2.*pass one of these ids instead"):
            client.resolve_fields(["Sprint"])
        assert [f.id for f in client.resolve_fields(["customfield_2"])] == ["customfield_2"]

    def test_extra_field_keys(self):
        sprint1 = JiraField("customfield_1", "Sprint", True, "")
        sprint2 = JiraField("customfield_2", "Sprint", True, "")
        points = JiraField("customfield_10016", "Story Points", True, "number")
        assert JiraClient.extra_field_keys([sprint1, sprint2, points]) == [
            "Sprint (customfield_1)", "Sprint (customfield_2)", "Story Points",
        ]


class TestPersonalDataReporting:
    """Jira lookups and the connection check give the shared directory its chance to report the
    cached accounts to Atlassian (ADR 0202)."""

    def _spy(self, client: JiraClient) -> MagicMock:
        spy = MagicMock()
        client._users.report_soon = spy
        return spy

    def test_check_connection_reports(self):
        client = make_client()
        client._client.myself.return_value = {"displayName": "Jane Doe"}
        spy = self._spy(client)
        client.check_connection()
        spy.assert_called_once_with(client._report_accounts)

    def test_failed_connection_check_does_not_report(self):
        client = make_client()
        client._client.myself.side_effect = RuntimeError("down")
        spy = self._spy(client)
        with pytest.raises(JiraClientError):
            client.check_connection()
        spy.assert_not_called()

    def test_resolve_user_names_reports(self, monkeypatch):
        fake_bulk(monkeypatch, {JANE_ID: "Jane Doe"})
        client = make_client()
        spy = self._spy(client)
        assert client.resolve_user_names([JANE_ID]) == {JANE_ID: "Jane Doe"}
        spy.assert_called_once_with(client._report_accounts)

    def test_find_users_reports(self, monkeypatch):
        monkeypatch.setattr(
            "privacyfence.atlassian_users.search_users",
            lambda *a: [AtlassianUser(JANE_ID, "Jane Doe")],
        )
        client = make_client()
        spy = self._spy(client)
        client.find_users("jane")
        spy.assert_called_once_with(client._report_accounts)

    def test_report_refreshes_an_expired_token_once(self, monkeypatch):
        outcome = jira_client_module.ReportOutcome({}, None)
        calls = []

        def report(session, accounts):
            calls.append((session, accounts))
            if len(calls) == 1:
                raise unauthorized_error()
            return outcome

        monkeypatch.setattr("privacyfence.atlassian_users.report_accounts", report)
        client = make_client()
        monkeypatch.setattr(client, "_try_refresh", lambda: True)
        assert client._report_accounts([(JANE_ID, None)]) is outcome
        assert len(calls) == 2 and calls[0][0] is client._session


# ---------------------------------------------------------------------------- #
# Attachments
# ---------------------------------------------------------------------------- #

ATTACHMENT_AUTHOR = {"accountId": "abcd1234", "displayName": "ann@example.com", "emailAddress": "ann@example.com"}
RAW_ATTACHMENTS = [
    {
        "self": "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/attachment/10001",
        "id": "10001",
        "filename": "export.html",
        "author": ATTACHMENT_AUTHOR,
        "created": "2026-12-01T10:00:00.000+0000",
        "size": 300000,
        "mimeType": "text/html",
        "content": "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/attachment/content/10001",
        "thumbnail": "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/attachment/thumbnail/10001",
    },
    {
        "self": "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/attachment/10002",
        "id": 10002,
        "filename": "logo.svg",
        "author": ATTACHMENT_AUTHOR,
        "created": "2026-12-02T10:00:00.000+0000",
        "size": 1200,
        "mimeType": "image/svg+xml",
        "content": "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/attachment/content/10002",
    },
]
MASKED_AUTHOR = mask_emails("ann@example.com", "abcd1234")
SIMPLIFIED_ATTACHMENTS = [
    {
        "id": "10001", "name": "export.html", "mime_type": "text/html", "size_bytes": 300000,
        "created": "2026-12-01T10:00:00.000+0000", "author": MASKED_AUTHOR,
    },
    {
        "id": "10002", "name": "logo.svg", "mime_type": "image/svg+xml", "size_bytes": 1200,
        "created": "2026-12-02T10:00:00.000+0000", "author": MASKED_AUTHOR,
    },
]
ATTACHMENT_URL = "https://api.atlassian.com/ex/jira/cloud-1/rest/api/3/attachment/content/10001"


class TestGetIssueAttachments:
    def test_parses_every_field(self):
        client = make_client()
        client._client.issue.return_value = {"fields": {"attachment": RAW_ATTACHMENTS}}
        attachments = client.get_issue_attachments("ENG-1")
        client._client.issue.assert_called_once_with("ENG-1", fields="attachment")
        assert [asdict(a) for a in attachments] == SIMPLIFIED_ATTACHMENTS
        assert "@" not in attachments[0].author

    def test_no_attachments(self):
        client = make_client()
        client._client.issue.return_value = {"fields": {"attachment": None}}
        assert client.get_issue_attachments("ENG-1") == []
        client._client.issue.return_value = {}
        assert client.get_issue_attachments("ENG-1") == []

    def test_requires_issue_key(self):
        with pytest.raises(JiraClientError, match="get_issue_attachments requires an issue key"):
            make_client().get_issue_attachments("")

    def test_failure_is_wrapped(self):
        client = make_client()
        client._client.issue.side_effect = Exception("boom")
        with pytest.raises(JiraClientError, match=r"get_issue_attachments\('ENG-1'\) failed: boom"):
            client.get_issue_attachments("ENG-1")

    def test_attachment_without_author_or_type(self):
        client = make_client()
        client._client.issue.return_value = {"fields": {"attachment": [{"id": "7", "filename": "a.bin"}]}}
        assert asdict(client.get_issue_attachments("ENG-1")[0]) == {
            "id": "7", "name": "a.bin", "mime_type": "application/octet-stream", "size_bytes": 0,
            "created": "", "author": "",
        }


class TestSimplifyAttachments:
    def test_list_is_the_six_key_dicts(self):
        assert simplify_field_value(RAW_ATTACHMENTS) == SIMPLIFIED_ATTACHMENTS

    def test_attachment_without_author_has_empty_author(self):
        raw = {"id": "1", "filename": "a", "mimeType": "text/plain", "size": 3, "content": "https://x"}
        assert simplify_field_value(raw) == {
            "id": "1", "name": "a", "mime_type": "text/plain", "size_bytes": 3, "created": "", "author": "",
        }

    def test_filename_without_mime_type_keeps_the_generic_path(self):
        assert simplify_field_value({"filename": "a", "other": 1, "self": "https://x"}) == {"filename": "a", "other": 1}

    def test_get_issue_extra_field(self):
        client = make_client()
        client._client.get_all_fields.return_value = [
            {"id": "attachment", "name": "Attachment", "custom": False, "schema": {"type": "array"}},
        ]
        client._client.issue.return_value = {"key": "ENG-1", "fields": {"attachment": RAW_ATTACHMENTS}}
        issue = client.get_issue("ENG-1", ["Attachment"])
        assert issue.extra_fields == {"Attachment": SIMPLIFIED_ATTACHMENTS}


class TestFetchAttachmentBytes:
    @staticmethod
    def _client(response=None, error=None):
        client = make_client()
        client._session = MagicMock()
        if error is not None:
            client._session.get.side_effect = error
        else:
            client._session.get.return_value = response
        return client

    @staticmethod
    def _http_error(status: int) -> requests.HTTPError:
        response = MagicMock()
        response.status_code = status
        response.raise_for_status.side_effect = requests.HTTPError(
            f"{status} for url: https://api.media.atlassian.com/file/x?token=abc", response=response,
        )
        return response.raise_for_status.side_effect

    def test_returns_bytes_from_the_api_host(self):
        response = MagicMock(content=b"<html></html>")
        client = self._client(response)
        assert client.fetch_attachment_bytes("10001") == b"<html></html>"
        client._session.get.assert_called_once_with(ATTACHMENT_URL, headers={"Accept": "*/*"})

    @pytest.mark.parametrize("bad", ["", "abc", "10001/../x", "10001?x=1", " 10001", "10001\n", "1" * 21])
    def test_rejects_anything_but_an_id(self, bad):
        client = self._client(MagicMock())
        with pytest.raises(JiraClientError, match="must be a Jira attachment id"):
            client.fetch_attachment_bytes(bad)
        client._session.get.assert_not_called()

    def test_404_names_only_the_status(self):
        response = MagicMock()
        response.raise_for_status.side_effect = self._http_error(404)
        with pytest.raises(JiraClientError) as info:
            self._client(response).fetch_attachment_bytes("10001")
        assert str(info.value) == "fetch_attachment_bytes failed: HTTP 404"
        assert info.value.__cause__ is None and info.value.__suppress_context__

    def test_persistent_401(self, monkeypatch):
        response = MagicMock()
        response.raise_for_status.side_effect = self._http_error(401)
        client = self._client(response)
        monkeypatch.setattr(client, "_try_refresh", lambda: False)
        with pytest.raises(JiraClientError) as info:
            client.fetch_attachment_bytes("10001")
        assert str(info.value) == "fetch_attachment_bytes failed: HTTP 401"

    def test_connection_error_has_no_url(self):
        client = self._client(error=requests.ConnectionError("x https://api.media.atlassian.com/file/x?token=abc"))
        with pytest.raises(JiraClientError) as info:
            client.fetch_attachment_bytes("10001")
        assert str(info.value) == "fetch_attachment_bytes failed: ConnectionError"
        assert "token=" not in str(info.value) and "http" not in str(info.value)

    def test_first_401_then_refresh_retries(self, monkeypatch):
        bad = MagicMock()
        bad.raise_for_status.side_effect = self._http_error(401)
        good = MagicMock(content=b"ok")
        client = self._client()
        client._session.get.side_effect = [bad, good]
        monkeypatch.setattr(client, "_try_refresh", lambda: True)
        assert client.fetch_attachment_bytes("10001") == b"ok"
        assert client._session.get.call_count == 2
