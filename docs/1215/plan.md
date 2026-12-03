# Plan: a scoped token's personal-data boxes cover `confluence_download_attachment`

> Historical record once merged: read it only to understand why a change was made.

## Summary

**Use it:** Create a scoped token in Settings → Scoped tokens, add a rule that covers a Confluence space (verb download), and tick **Let reads return personal data** and/or **Let exports, downloads and page uploads carry personal data**. A routine that calls `confluence_download_attachment` with that token is then auto-accepted even when the personal-data scan finds something in the attachment, the way `drive_download_file` is today. The reads box covers an attachment that comes back inside the tool result; the exports box covers one delivered as a one-time link.

**Scope:** `confluence_download_attachment` joins the two personal-data tool sets next to `drive_download_file`. Confluence delivery now follows what the approval was told (inline or link), and a token with only the reads box is refused instead of given a link, also when the scan found nothing (as for Drive under ADR 0338). `privacyfence_check_policy`, the denial text, Settings help, the sync preflight note and the docs name Confluence attachment downloads. Not changed: `gmail_download_attachment`, privacyfence-sync recipe format, the scan itself.

**Security:** This widens what an unattended token may release to the AI system. Both boxes stay opt-in per token and only a token rule that covers the call lifts the scan.

**Review focus:** the binding delivery in `_deliver_org_attachment` and its coupling with `content_reaches_result` and the set change, which must land together (3.3), the single shared predicate that decides a reads-only inline call (3.2), and the wording that tells people which attachments stay unscanned (3.6).

## 1. Goal

Issue [#1215](https://github.com/privacyfence/privacyfence/issues/1215) asks that `confluence_download_attachment` work under a scoped token "if IP addresses allowed like drive download allows it today". "IP addresses" is one of the personal-data scan's categories (`src/privacyfence/pii_detector.py:181`), so the ask is read as: a token's personal-data allowance must lift the scan for Confluence attachment downloads exactly as ADR 0173 and ADR 0338 do for Drive downloads.

## 2. Current state

- `src/privacyfence/auto_accept.py:419-444`: `PERSONAL_DATA_RULE_TOOLS` (exports box, includes `drive_download_file`), `PERSONAL_DATA_READ_TOOLS` (reads box) and `PERSONAL_DATA_INLINE_READ_TOOLS = {drive_download_file}` (ADR 0338: an inline call uses the reads box, a link call the exports box).
- `src/privacyfence/gate.py:796-826` `_personal_data_rule` is driven by those sets and by `content_reaches_result`. `gate.py:1783` `_pii_denial_text` lists what the boxes can lift.
- `src/privacyfence/web/mcp_dispatch.py:87-112` `_pii_gate` hard-codes `if tool == "drive_download_file": return "allowed_unless_inline"` (line 110).
- `src/privacyfence/connectors/drive.py:1440-1520`: Drive passes `content_reaches_result=(delivery == "inline_base64")`, computes `reads_only`, and `_deliver_org_download(allow_inline, allow_staged)` keeps the gate's estimate binding and refuses instead of staging for a reads-only token.
- `src/privacyfence/connectors/confluence.py:500-634`: `_download_attachment` tells the gate `delivery` but not `content_reaches_result`; `_deliver_org_attachment` returns inline whenever the real bytes fit (even for a call approved as `staged_link`) and stages a link even for a call approved as inline. Today that leaks nothing because the tool is in no personal-data set; it would the moment the tool joins one.
- A token rule can already cover the call: `policy/resource_registry.py:323` maps `confluence.download_attachment` to `approved_space_keys`, matched in `policy/scopes.py:154` from `raw_data["space_key"]`.
- Local mode has no separate delivery path: `download_config or DownloadDeliveryConfig()` sends both modes through `_deliver_org_attachment`.
- Pattern commit: `63ad0bee7` (ADR 0338), same shape for Drive.

## 3. Design

Options weighed (architect role): **A** copy Drive's approach and extract the shared reads-only check (chosen); **B** exports box only (rejected: a small attachment comes back inline and would still need a box that never covers it, so a reads-only token gets nothing, and binding delivery is needed anyway); **C** one shared delivery helper for Drive, Confluence and Gmail (rejected for this change: it rewrites Drive's path that ADR 0338 just shipped and Gmail, which is out of scope; a follow-up).

### 3.1 Tool sets (`src/privacyfence/auto_accept.py`)

Add `"confluence_download_attachment"` to `PERSONAL_DATA_RULE_TOOLS` and to `PERSONAL_DATA_INLINE_READ_TOOLS`. Extend the two comments to cite ADR 0340. `_personal_data_rule` is unchanged.

### 3.2 One predicate for "reads-only token, call approved as inline" (`src/privacyfence/gate.py`)

New public function next to `_personal_data_rule`:

```python
def reads_only_inline_download(delivery: str) -> bool:
    """True when this call is made with a live scoped token that has allow_personal_data_reads but not
    allow_personal_data, and the approval was told the content comes back inline (ADR 0338, 0340)."""
    scope = current_token_scope()
    return (
        delivery == "inline_base64" and scope is not None and scope is not REVOKED_SCOPE
        and scope.allow_personal_data_reads and not scope.allow_personal_data
    )
```

`drive.py` replaces its local `reads_only` expression (lines 1444-1448) with `gate.reads_only_inline_download(delivery)` and drops imports that become unused. No Drive behaviour changes. The denial text in `_pii_denial_text` becomes: `... A scoped token's personal-data allowances lift this only for Gmail message and thread reads, Slack channel, thread and search reads, Drive file content reads, Drive file version reads, Sheets value reads, Drive file and Confluence attachment downloads, exports and page uploads.` (it replaces "exports, downloads and page uploads", which also suggested `gmail_download_attachment`, no box covers it). Update the docstring above it to cite ADR 0340.

### 3.3 Binding delivery in Confluence (`src/privacyfence/connectors/confluence.py`)

In `_download_attachment`, after `delivery` is computed and before `gated_call`:

```python
inline_approved = delivery == "inline_base64"
reads_only = reads_only_inline_download(delivery)
```

Pass `content_reaches_result=inline_approved` to `gated_call` in the same commit that changes the sets (never separately). Call `self._deliver_org_attachment(page_id, attachment, fetched_bytes, cfg, allow_inline=inline_approved, allow_staged=not reads_only)`.

New `_deliver_org_attachment(self, page_id, attachment, fetched_bytes, cfg, allow_inline: bool, allow_staged: bool = True)`, mirroring `drive.py:_deliver_org_download`:

1. Early refusal, before any fetch: `if (not cfg.allow_disk_staging or not allow_staged) and not (allow_inline and cfg.fits_inline(attachment.size, attachment.name, attachment.media_type)): raise RuntimeError(cfg.over_inline_limit_message("This attachment", attachment.size))`.
2. Use `fetched_bytes` or fetch as today.
3. `if allow_inline:` try `cfg.inline_result(...)` and return it when not `None`.
4. `if not cfg.allow_disk_staging or not allow_staged: raise RuntimeError(cfg.over_inline_limit_message(f"\"{attachment.name}\"", size_bytes))`.
5. Stage the link as today.

Behaviour change for every caller, people approving by hand included: an attachment whose card says "link" is always delivered as a link, never inline, even when the real bytes turn out small. That is what the card promised. A Confluence reads-only token whose inline approval turns out too big is refused (text from `over_inline_limit_message`), never given a link.

### 3.4 `privacyfence_check_policy` (`src/privacyfence/web/mcp_dispatch.py`)

Replace `if tool == "drive_download_file":` (line 110) with `if tool in PERSONAL_DATA_INLINE_READ_TOOLS:`; it still returns `("allowed_unless_inline", "")`. The detail text for a reads-only token ("only when the file comes back inside the result") is unchanged. The three `pii_gate` values stay as they are.

### 3.5 User-visible texts

- `settings_window_html.py:1495`: `Only for calls made with this token, and only for Drive file and Confluence attachment downloads delivered as a file or a link, Grist, Salesforce and Jira exports, and Peek page uploads. Other calls still stop for review when personal data is found.`
- `settings_window_html.py:1502`: replace `and Drive downloads returned inside the result,` with `and Drive file and Confluence attachment downloads returned inside the result,`.
- `scoped_tokens.py:87` comment: `... Drive file/version/Sheets reads and inline Drive and Confluence downloads ...`.
- `sync/src/privacyfence_sync/preflight.py:32` `_PII_NOTE`: `... and inline Drive and Confluence downloads (see the README)`.
- `sync/README.md:134` and `:147`: add `confluence_download_attachment` next to `drive_download_file` with the same condition; copy the file to `plugins/privacyfence-sync/skills/privacyfence-sync-recipes/references/README.md`.
- Reference docs (retirement phase): `docs/approvals-and-policy.md` (449, 451, and a new row in the table at 447, "Confluence space", `confluence_download_attachment`), `docs/connect-claude-code.md:51`, `docs/how-it-works.md:73,150`, `docs/security-and-compliance.md:298`, `CHANGELOG.md`.

### 3.6 Content that stays unscanned (documented, not changed)

The pre-approval scan runs only for `is_prefetch_worthy` types with `0 < size <= 5 MB` and a successful prefetch (`confluence.py:553-566`). An attachment that is not prefetched, fails to prefetch, has size 0 or is `application/octet-stream` reaches the gate with nothing scanned, and a covering token rule auto-accepts it with or without either box. This is true today and is not widened. ADR 0340's Consequences and the `docs/approvals-and-policy.md` paragraph state it so the boxes are never read as a guarantee that content was scanned.

### 3.7 Rejected or left out

- **`gmail_download_attachment`** has the same non-binding shape (`gmail.py:1149,1177`) and is safe only because it is in no personal-data set. Out of scope; ADR 0340 says a future change must not simply add it to the sets.
- **privacyfence-sync `DOWNLOAD_TOOLS`** (`sync/src/privacyfence_sync/recipe.py:18`) is the recipe format of a separately released PyPI package (`openspec/specs/sync-recipes/spec.md`). The ask is about the gate, so the recipe format is untouched. A recipe step can still call the tool as an ordinary tool step; it only lacks `save_as`/file fetch. If the owner's routine needs that, it is a follow-up issue.
- **A third checkbox or a new `pii_gate` value:** rejected for the reasons in ADR 0338.

### 3.8 Spec change

`openspec/changes/confluence-download-personal-data/` is committed with this plan: a MODIFIED `tool-gating` requirement ("Scoped-token calls are deny-only against the token's own rules", whole block, with three added scenarios). No architecture-model change: no part def, port, composition or dependency changes (`sysml/model` names none of the touched code).

## 4. ADRs

- **ADR 0340** (`docs/adr/0340-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md`): `confluence_download_attachment` joins `PERSONAL_DATA_RULE_TOOLS` and `PERSONAL_DATA_INLINE_READ_TOOLS`; Confluence delivery becomes binding and a reads-only token is refused instead of given a link; `allowed_unless_inline` is no longer Drive-only; what stays unscanned. It amends ADR 0173, 0338 and 0216 (a Status-line note on each, nothing else in their bodies).

## 5. Manual steps

### Before implementation

None.

### After implementation

**1. Check the real routine (about 10 minutes).**

1. Open Settings → Scoped tokens in your PrivacyFence and create a test token with a rule for the Confluence space that holds a known attachment (scope Confluence space, verb download), and tick only **Let reads return personal data**. (Guide: https://github.com/privacyfence/privacyfence/blob/feature/confluence-download-personal-data/docs/connect-claude-code.md#scoped-tokens)
2. Use two attachments in that space, both of a readable type (text, PDF, Office document or image) and under 5 MB, otherwise the scan never runs and any covering rule auto-accepts them: a small one (under about 75 KB) and a large one (over about 100 KB), each containing something the scan flags, for example an IP address. Run your routine with that token against the small attachment: the call should succeed with the file inside the result.
3. Run it against the large attachment: the call should be denied. Create a second token with the same rule and only **Let exports, downloads and page uploads carry personal data** ticked and run the large attachment again: it should return a download link, and the small one should be denied.
4. In the Audit log, each successful call shows auto-accepted by the token with personal data detected.

Report back a pass or fail line for the pull request: `ma1: small attachment, reads box: passed/failed; large attachment, reads box denied: passed/failed; large attachment, exports box link: passed/failed; small attachment, exports box denied: passed/failed`.

## 6. Risks and open questions

- **Binding delivery may break an existing test** that expected inline after a staged estimate. If `tests/unit/connectors/test_confluence_connector.py` has such a test, the worker stops with `status=blocked` and reports the test; it does not weaken the rule.
- **Metadata size vs real bytes.** Whether Confluence's `fileSize` ever differs from the downloaded bytes could not be settled offline; the design is correct either way (estimate is binding, refuse on mismatch for a reads-only token). Best assumption recorded; no research request was made.
- **Preflight** warns for Confluence with a reads-only token even when the run turns out inline: the same conservative `applies` ADR 0338 accepted.
- **Routine may need `save_as`.** If the owner's routine is a privacyfence-sync recipe, this change alone may not make it usable; a follow-up issue covers the recipe format.
- **`dod_conditional`** for `connectors/**` owes a QA row: dispatch `qa-record-fixture.yml` on `main` with `branch=` (see `ci.dispatchable`); it is not a manual step. This change does not alter the Confluence client, so a fixture diff is not expected; any diff is read as `docs/connector-qa.md` says.
- **Test-architect** findings (non-blocking) are listed under Roles in the final reply.

## Implementation manifest

```yaml
plan_slug: confluence-download-personal-data
feature_branch: feature/confluence-download-personal-data
tracking_issue: 1215
spec_change: confluence-download-personal-data
max_parallel: 2
manual_before: []
manual_after:
  - id: ma1-real-routine-download
    title: Download a real Confluence attachment with a scoped token under each box
    why: A real Confluence space, a real routine and the passkey-gated Settings page are outside CI; this confirms the inline and link cases end to end.
verify_after_merge:
  - 'python3 -m pytest tests/unit -q'
final_checks:
  - 'tld plan deviations check --file docs/1215/deviations.md --plan docs/1215/plan.md --all exits 0'
  - 'docs/adr/0340-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md exists, is Accepted, and has a row in docs/adr/README.md'
  - 'CHANGELOG.md has an entry under ## [Unreleased] and no version heading'
  - 'tld ops docs-index check --profile .tld/toolkit.yaml exits 0'
  - 'tld ops spec validate --profile .tld/toolkit.yaml exits 0 and openspec/changes/confluence-download-personal-data does not exist'
phases:
  - id: p1-gate-and-connector
    title: Cover Confluence attachment downloads in the gate with binding delivery
    depends_on: []
    complexity: M
    touches:
      - src/privacyfence/auto_accept.py
      - src/privacyfence/gate.py
      - src/privacyfence/connectors/confluence.py
      - src/privacyfence/connectors/drive.py
      - src/privacyfence/web/mcp_dispatch.py
      - tests/unit/test_gate.py
      - tests/unit/connectors/test_confluence_connector.py
      - tests/unit/connectors/test_drive_connector.py
      - tests/unit/web/test_mcp_dispatch.py
    brief: |
      Read first: docs/1215/plan.md (sections 2 and 3.1-3.4), docs/adr/0338-the-reads-flag-of-a-scoped-token-covers-drive-version-sheets-and-inline-download-reads.md, docs/coding-and-testing-guidelines.md (1.5 and 2.11). Pattern commit: 63ad0bee7.
      Do not edit any path outside `touches`. If a protected path needs a change, report protected-change: <path> - <why> with the diff.
      1. src/privacyfence/gate.py: add the public function `reads_only_inline_download(delivery: str) -> bool` exactly as in plan section 3.2, directly after `_personal_data_rule`. Change `_pii_denial_text` to the wording of 3.2 and update its docstring and `_personal_data_rule`'s docstring to cite ADR 0340.
      2. src/privacyfence/auto_accept.py: add "confluence_download_attachment" to PERSONAL_DATA_RULE_TOOLS and PERSONAL_DATA_INLINE_READ_TOOLS; extend both comments to cite ADR 0340.
      3. src/privacyfence/connectors/drive.py: replace the local `reads_only` expression with `reads_only_inline_download(delivery)` imported from the gate module the same way `gated_call` is imported; remove imports that become unused (`ruff check .` must pass). No behaviour change.
      4. src/privacyfence/connectors/confluence.py: implement plan section 3.3 exactly: `inline_approved`, `reads_only`, `content_reaches_result=inline_approved` in the same edit as step 2's sets, the new `_deliver_org_attachment` signature and its five steps.
      5. src/privacyfence/web/mcp_dispatch.py: change line 110 as plan section 3.4 says. Do not touch the detail texts.
      6. Tests, extending the existing files (guidelines 2.4, 2.8, 2.11):
         a. tests/unit/test_gate.py, class TestPersonalDataRules: add a helper `_confluence_download(**overrides)` modelled on `_drive_download` (about line 2604) with operation `confluence.download_attachment`, predicate `approved_space_keys`, value ("ENG",), connector `confluence`, tool `confluence_download_attachment`, `args={"page_id": "p1", "attachment_name": "report.pdf"}` and `raw_data={"space_key": "ENG"}` (the connector passes `args` without a space key; the rule must match through `raw_data`). Add `test_flag_applies_to_confluence_download_delivered_as_a_link`, `test_confluence_inline_download_keeps_the_scan_with_only_the_exports_flag`, `test_reads_flag_lets_an_inline_confluence_download_through`, `test_reads_flag_alone_does_not_lift_a_confluence_download_delivered_as_a_link` (copy the four Drive tests at about lines 2612-2665); in the two auto-accept tests also assert `entry["allowed_by"] == "token_rule"` (see `audit_log.allowed_by_for`). Add `test_reads_flag_does_not_lift_an_inline_confluence_download_from_an_uncovered_space` (same rule, reads-only token, `raw_data={"space_key": "OPS"}`, `content_reaches_result=True`: `GateDeniedError`, audit decisions `["denied_scoped_token"]`). Add `test_reads_only_inline_download_predicate`, parametrized over six rows `(scope, delivery, expected)`: no token, `REVOKED_SCOPE`, reads-only with `inline_base64`, reads-only with `staged_link`, both boxes with `inline_base64`, exports-only with `inline_base64`; set each scope with `scoped_tokens.token_scope(...)`, never by patching `current_token_scope`. Add `test_denial_text_names_confluence_attachment_downloads`.
         b. tests/unit/connectors/test_confluence_connector.py, class TestOrgModeDownloadDelivery: add `test_gate_is_told_content_reaches_result_for_an_inline_estimate` (`_org_connector(inline_max_bytes=1_000)`, `_attachment(size=20)`: `gated_call_spy[0]["content_reaches_result"] is True`) and `test_gate_is_told_content_does_not_reach_the_result_for_a_link_estimate` (`_org_connector(inline_max_bytes=10)`, `_attachment(size=5000)`: `is False`); `test_a_link_estimate_is_never_delivered_inline_when_the_real_bytes_are_small` (as the second fixture but the fetched bytes are `b"tiny"`: result `delivery == "link"`, `"content_base64" not in result`, `gated_call_spy[0]["delivery"] == "staged_link"`); `test_reads_only_token_is_refused_when_an_inline_estimate_turns_out_too_big` and `test_exports_token_still_gets_a_link_when_an_inline_estimate_turns_out_too_big` (copy tests/unit/connectors/test_drive_connector.py:924-967 and adapt the fakes). The existing Drive tests stay unchanged and guard the refactor of drive.py.
         c. tests/unit/web/test_mcp_dispatch.py: parametrize over `(connector, tool)` = `("drive", "drive_download_file")` and `("confluence", "confluence_download_attachment")` the tests `test_pii_gate_allowed_unless_inline_for_drive_download` (about line 813; assert `("allowed_unless_inline", "")`), `test_pii_gate_for_drive_download_with_only_the_reads_flag` (expected detail built with an f-string over the tool: `f"the token allows personal data in {tool} only when the file comes back inside the result, so the personal-data scan applies to a download delivered as a link"`) and `test_pii_gate_for_drive_download_with_both_flags`; add `confluence_download_attachment` to the assertions of `test_pii_scan_tool_sets_stay_in_step_with_the_gate_table` (in `PERSONAL_DATA_INLINE_READ_TOOLS`, gate `review`).
      7. Run `ruff check .`, `python3 -m pytest tests/unit -q`, `python3 -m pytest tests/integration/test_mcp_daemon_contract.py -q` (guidelines 2.7: the change touches web/mcp_dispatch.py), `python3 -m mypy src/privacyfence`, `python3 scripts/mypy_strict_modules.py`.
      Stop condition: if an existing test fails because it expected inline delivery after a link estimate, stop with status=blocked and name the test; never weaken the binding rule. If `gate` cannot import into `confluence.py` without a cycle, stop with status=blocked.
      Report `docs-changed:` lines: none expected.
    acceptance:
      - '`python3 -m pytest tests/unit/test_gate.py::TestPersonalDataRules -q -k "confluence or reads_only_inline or denial_text_names"` passes and `--co -q` for the same selection lists at least 8 tests'
      - '`python3 -m pytest tests/unit/connectors/test_confluence_connector.py::TestOrgModeDownloadDelivery -q -k "gate_is_told or never_delivered_inline or turns_out_too_big"` passes and `--co -q` for the same selection lists 5 tests'
      - '`python3 -m pytest tests/unit/web/test_mcp_dispatch.py -q` passes'
      - '`grep -n "confluence_download_attachment" src/privacyfence/auto_accept.py` shows the two new set entries'
      - '`grep -n ''tool == "drive_download_file"'' src/privacyfence/web/mcp_dispatch.py` prints nothing'
      - '`grep -n "reads_only_inline_download" src/privacyfence/connectors/drive.py src/privacyfence/connectors/confluence.py` prints a use in each'
      - '`python3 -m pytest tests/integration/test_mcp_daemon_contract.py -q` passes'
      - '`ruff check .` and `python3 -m mypy src/privacyfence` exit 0'
      - 'Scenarios "Confluence attachment returned inside the result", "Confluence attachment delivered as a link" and "Delivery follows what the gate was told" are each proved by a test named above'
  - id: p2-user-texts
    title: Name Confluence attachment downloads in Settings help, the sync note and the sync README
    depends_on: []
    complexity: S
    touches:
      - src/privacyfence/settings_window_html.py
      - src/privacyfence/scoped_tokens.py
      - sync/src/privacyfence_sync/preflight.py
      - sync/README.md
      - plugins/privacyfence-sync/skills/privacyfence-sync-recipes/references/README.md
      - tests/unit/test_settings_window_html.py
      - sync/tests/test_preflight.py
    brief: |
      Read first: docs/1215/plan.md (section 3.5), sync/README.md lines 125-150.
      Do not edit any path outside `touches`.
      1. src/privacyfence/settings_window_html.py line 1495: the string is split over lines 1495-1496 (`... delivered as a file, Grist, ' +` / `'Salesforce and Jira exports, ...`); change only the words `only for Drive downloads delivered as a file, Grist, ` to `only for Drive file and Confluence attachment downloads delivered as a file or a link, Grist, ` and leave the rest of both lines as it is; line 1502: replace `and Drive downloads returned inside the result,` with `and Drive file and Confluence attachment downloads returned inside the result,`.
      2. src/privacyfence/scoped_tokens.py line 87: change only the trailing comment to `# ADR 0219, 0254, 0338, 0340: Gmail, Slack, Drive file/version/Sheets reads and inline Drive and Confluence downloads may carry personal data`.
      3. sync/src/privacyfence_sync/preflight.py line 32: change `inline Drive downloads` to `inline Drive and Confluence downloads`.
      4. sync/README.md: at line 134 and line 147 add after the `drive_download_file` bullet one new bullet each: after line 135 (the end of the first-box bullet) `  - `confluence_download_attachment` when the attachment is delivered as a link (a small attachment comes back inside the tool result instead, which the second box below covers);` and after line 147 `  - `confluence_download_attachment` when the attachment comes back inside the result (a download delivered as a link needs the first box).`; keep the surrounding list order. Then `cp sync/README.md plugins/privacyfence-sync/skills/privacyfence-sync-recipes/references/README.md`.
      5. Tests: update the assertions in tests/unit/test_settings_window_html.py and sync/tests/test_preflight.py that match the old strings (grep for `inline Drive downloads` and `Drive downloads returned inside the result`) to the new strings.
      6. Run `python3 -m pytest tests/unit/test_settings_window_html.py -q`, `pip install -e "./sync[test]"`, then `pytest sync/tests -q --cov=privacyfence_sync --cov-branch --cov-report=term-missing --cov-fail-under=100`, `mypy sync/src` and `bandit -r sync/src`.
      Stop condition: if a test asserts the old string in a file not listed in `touches`, stop with status=blocked and name it.
    acceptance:
      - '`python3 -m pytest tests/unit/test_settings_window_html.py -q` passes'
      - '`pytest sync/tests -q --cov=privacyfence_sync --cov-branch --cov-fail-under=100` passes'
      - '`grep -c "Drive file and Confluence attachment downloads" src/privacyfence/settings_window_html.py` prints 2'
      - '`grep -c "inline Drive and Confluence downloads" sync/src/privacyfence_sync/preflight.py` prints 1'
      - '`diff sync/README.md plugins/privacyfence-sync/skills/privacyfence-sync-recipes/references/README.md` prints nothing'
  - id: p3-retire
    title: Write ADR 0340, update the reference docs and changelog, archive the spec change
    depends_on: [p1-gate-and-connector, p2-user-texts]
    complexity: M
    touches:
      - docs/adr/0340-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md
      - docs/adr/0173-personal-data-is-allowed-per-scoped-token-not-per-rule.md
      - docs/adr/0338-the-reads-flag-of-a-scoped-token-covers-drive-version-sheets-and-inline-download-reads.md
      - docs/adr/0216-privacyfence-check-policy-reports-whether-the-personal-data-scan-applies.md
      - docs/adr/README.md
      - docs/approvals-and-policy.md
      - docs/connect-claude-code.md
      - docs/how-it-works.md
      - docs/security-and-compliance.md
      - CHANGELOG.md
      - openspec/**
    brief: |
      Read first: docs/1215/plan.md (sections 3 and 4), docs/adr/README.md, docs/adr/0338-the-reads-flag-of-a-scoped-token-covers-drive-version-sheets-and-inline-download-reads.md (the template to copy), docs/1215/deviations.md.
      Do not edit any path outside `touches`.
      1. Write docs/adr/0340-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md in the shape of ADR 0338 (Status Accepted, today's date, Implemented; Amends 0173, 0338, 0216; Context citing issue 1215; Decision from plan sections 3.1-3.4; Alternatives A/B/C and the Gmail and sync items of 3.7; Consequences incl. the unscanned-content paragraph of 3.6 and the behaviour change of 3.3 and that a reads-only token's too-big inline approval is refused even when the scan found nothing; Verification naming the tests of phase p1 as built, per deviations.md; Related). Never retell the plan; state the decision in full.
      2. Add one line `Amended by [ADR 0340](0340-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md): ...` to the Status block of ADRs 0173, 0338 and 0216 and change nothing else in them. Add the 0340 row to docs/adr/README.md after the 0339 row and in the Status cell of the 0173 row append `, 0340` after `0338` ("amended by 0219, 0236, 0338, 0340"), in the 0216 row write `Accepted; amended by 0338, 0340`, and in the 0338 row write `Accepted; amends 0254, 0173, 0216; amended by 0340`.
      3. docs/approvals-and-policy.md: add the table row "Confluence space | `confluence_download_attachment`" next to the Drive download row in the table at line 447 (copy that row's shape); in the paragraphs at lines 449 and 451 name Confluence attachment downloads beside Drive downloads, and add the sentence: `An attachment whose content was not scanned (not a readable type, empty, over 5 MB, or its preview failed) is auto-accepted by a covering token rule whether or not either box is ticked.` Link ADR 0340.
      4. docs/connect-claude-code.md line 51, docs/how-it-works.md lines 73 and 150 and docs/security-and-compliance.md line 298: add `and Confluence` after `Drive` where they name Drive downloads, and in how-it-works.md:150 say `allowed_unless_inline` also covers a Confluence attachment download.
      5. CHANGELOG.md: under `## [Unreleased]` add `### Changed` (if absent) with one line: `A scoped token's personal-data boxes now cover confluence_download_attachment like drive_download_file: the reads box for an attachment returned inside the result, the exports and downloads box for one delivered as a link (#1215). A Confluence download is now delivered the way its approval said, inline or as a link.` Never open a version heading.
      6. Spec: reconcile openspec/changes/confluence-download-personal-data/ with docs/1215/deviations.md; confirm `git diff --quiet $(git merge-base HEAD origin/main) origin/main -- openspec/specs` exits 0, otherwise stop with status=blocked; run `tld ops spec archive --profile .tld/toolkit.yaml confluence-download-personal-data`; `tld ops spec validate --profile .tld/toolkit.yaml` must exit 0; `grep -rn "TBD" openspec/specs` must print nothing; commit the moved change and the updated specs.
      7. Run `tld ops docs-index check --profile .tld/toolkit.yaml` until it exits 0. The docs index (docs/README.md) needs no row for a new ADR (the ADR index holds it); if the check says otherwise, add the row it asks for.
      8. QA row (`dod_conditional` for connectors/**): once the branch is pushed, dispatch `qa-record-fixture.yml` on `main` with inputs `connector=confluence` and `branch=<the feature branch>` (see `ci.dispatchable`), wait for the run, pull the branch and read any fixture diff as docs/connector-qa.md says (no account identifier, tenant URL, token or private content). No fixture diff is expected. Report the run URL; a run that cannot be dispatched is reported as blocked by the missing capability, never marked done.
      Stop condition: if the ADR number 0340 is taken on `origin/main`, stop with status=blocked and name the next free number.
    acceptance:
      - '`test -f docs/adr/0340-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md` and `grep -c "Accepted" docs/adr/0340-*.md` is at least 1'
      - '`grep -n "0340" docs/adr/README.md` prints the new row and the three amended rows'
      - '`grep -n "Confluence" docs/approvals-and-policy.md` shows the new table row and both paragraphs'
      - '`grep -n "1215" CHANGELOG.md` shows the entry under `## [Unreleased]`, and `grep -n "^## \[" CHANGELOG.md | head -2` shows no new version heading'
      - '`tld ops spec validate --profile .tld/toolkit.yaml` exits 0 and `ls openspec/changes/confluence-download-personal-data` fails (it moved to openspec/changes/archive/)'
      - '`grep -rn "TBD" openspec/specs` prints nothing'
      - '`tld ops docs-index check --profile .tld/toolkit.yaml` exits 0'
```
