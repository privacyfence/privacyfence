# ADR 0341: A scoped token's personal-data boxes cover Confluence attachment downloads

## Status

Accepted — 2026-12-03. Implemented.
Amends ADR 0173, ADR 0338 and ADR 0216. Relates to ADR 0157 and 0219.

## Context

Issue [#1215](https://github.com/privacyfence/privacyfence/issues/1215): a routine that holds a scoped token can download a
Drive file when the personal-data scan finds something, if one of the token's rules covers the call and
the matching box is ticked (ADR 0173, ADR 0338). The same routine cannot download a Confluence
attachment: `confluence_download_attachment` is in no personal-data tool set, so a flagged attachment is
denied with "needs a person's confirmation" even though a token rule covers the space.

Putting the tool into the sets is not enough, because Confluence's delivery does not follow what the
approval was told. `_deliver_org_attachment` returned the content inline whenever the real bytes fit,
even for a call approved as a staged link, and staged a link even for a call approved as inline. While
the tool was in no set that leaked nothing. Once a box depends on whether the content reaches the AI
system, it would: a call approved under the exports box could return the content inline, and a call
approved under the reads box could hand out a link.

## Decision

- `confluence_download_attachment` joins `PERSONAL_DATA_RULE_TOOLS` and `PERSONAL_DATA_INLINE_READ_TOOLS`
  (ADR 0338), like `drive_download_file`. `_personal_data_rule` is unchanged: it uses
  `allow_personal_data_reads` when `content_reaches_result` is true and `allow_personal_data`
  otherwise. A rule of the token that covers the call (the space key of the attachment's page) is still
  required. The scan still runs and the audit entry is `auto_accepted` with `pii_detected: true` and
  `rule_source: "token"`.
- One public predicate, `gate.reads_only_inline_download(delivery)`, answers "this call is made with a live
  scoped token that has the reads box but not the exports box, and the approval was told the content
  comes back inline". Drive and Confluence both use it; Drive's behaviour does not change.
- Confluence delivery is binding. `_download_attachment` tells the gate `content_reaches_result` from the
  delivery the estimate chose, and `_deliver_org_attachment(..., allow_inline, allow_staged)` delivers
  exactly that way:
  - a call approved as a link is delivered as a link, never inline, even when the real bytes turn out
    small;
  - a call approved as inline is returned inline when the real bytes fit, otherwise it is staged as a
    link, except that a reads-only token is refused with the existing over-limit text and is never given
    a link, so personal data cannot leave through a link without the exports box;
  - the refusal also happens before any fetch when staging is not allowed and the attachment cannot fit
    inline, and it happens for a reads-only token whose inline approval turns out too big even when the
    scan found nothing.
- `privacyfence_check_policy`: `_pii_gate` returns `allowed_unless_inline` for every tool in
  `PERSONAL_DATA_INLINE_READ_TOOLS`, no longer only for `drive_download_file`. A token with both boxes
  gets `allowed_by_token`, one with only the reads box gets `applies`, with the detail naming the tool.
  The three `pii_gate` values stay as they are.
- The denial text, the Settings help under the two boxes, `sync`'s preflight note and the reference docs
  name Confluence attachment downloads beside Drive downloads.

## Alternatives considered

- **A. Copy Drive's approach and extract the shared reads-only predicate.** Chosen.
- **B. Cover Confluence with the exports box only.** A small attachment comes back inline, so a reads-only
  token would get nothing for it, and the delivery would have to become binding anyway.
- **C. One delivery helper shared by Drive, Confluence and Gmail.** It rewrites the Drive path that ADR 0338
  just shipped and reaches Gmail, which is out of scope. A follow-up can do it.
- **`gmail_download_attachment`** has the same non-binding delivery shape and is safe only because it is in
  no personal-data set. A future change must make its delivery binding before it adds the tool to the sets.
- **privacyfence-sync `DOWNLOAD_TOOLS`** is the recipe format of a separately released PyPI package and is
  untouched. A recipe step can still call the tool as an ordinary tool step; it only lacks `save_as`.
- **A third checkbox or a new `pii_gate` value** are rejected for the reasons in ADR 0338.

## Consequences

- Tokens that already carry a box gain this case: personal data in a covered Confluence attachment reaches
  the AI system (reads box, inline) or a one-time link (exports box) without a person seeing it first. The
  person can create a replacement token without the box.
- **Behaviour change for every caller, people approving by hand included:** an attachment whose approval
  card says "link" is now always delivered as a link, never inline, even when the real bytes turn out
  small. That is what the card promised.
- A reads-only token's download delivered as a link is still denied, and an inline approval that turns out
  too big for the result is refused instead of staged, also when the scan found nothing.
- **Content that stays unscanned.** The pre-approval scan reads text extracted from text, PDF, .docx, .pptx and .xlsx
  attachments with a size above 0 and up to 5 MB and a successful preview. An image (there is no OCR), a
  type other than text, PDF, .docx, .pptx or .xlsx (older .doc, .xls and .ppt files included), an empty file, a file over 5 MB, a file with no extractable text (for
  example a PDF with no text layer) and a file whose preview failed all reach the gate with nothing scanned,
  and a covering token rule auto-accepts them whether or not either box is ticked. This was already true and
  is not widened. A zip is unscanned too: only the list of file names inside it is scanned. The boxes are not a guarantee that the content was scanned.
- `allowed_unless_inline` now means a token with only the reads box for either download tool. Preflight
  warns for these tools with a reads-only token even when the run turns out inline, because `applies` is
  conservative (ADR 0216).

## Verification

- `tests/unit/test_gate.py` (`TestPersonalDataRules`): `test_flag_applies_to_confluence_download_delivered_as_a_link`,
  `test_confluence_inline_download_keeps_the_scan_with_only_the_exports_flag`,
  `test_reads_flag_lets_an_inline_confluence_download_through`,
  `test_reads_flag_alone_does_not_lift_a_confluence_download_delivered_as_a_link`,
  `test_reads_flag_does_not_lift_an_inline_confluence_download_from_an_uncovered_space`,
  `test_reads_only_inline_download_predicate`, `test_denial_text_names_confluence_attachment_downloads`.
- `tests/unit/connectors/test_confluence_connector.py` (`TestOrgModeDownloadDelivery`):
  `test_gate_is_told_content_reaches_result_for_an_inline_estimate`,
  `test_gate_is_told_content_does_not_reach_the_result_for_a_link_estimate`,
  `test_a_link_estimate_is_never_delivered_inline_when_the_real_bytes_are_small`,
  `test_reads_only_token_is_refused_when_an_inline_estimate_turns_out_too_big`,
  `test_exports_token_still_gets_a_link_when_an_inline_estimate_turns_out_too_big`.
- `tests/unit/web/test_mcp_dispatch.py` (`TestCheckPolicy`): `test_pii_gate_allowed_unless_inline_for_drive_download`,
  `test_pii_gate_for_drive_download_with_only_the_reads_flag`,
  `test_pii_gate_for_drive_download_with_both_flags` (each over Drive and Confluence),
  `test_pii_scan_tool_sets_stay_in_step_with_the_gate_table`.
- `tests/unit/test_settings_window_html.py`, `sync/tests/test_preflight.py`.

## Related

- ADR [0338](0338-the-reads-flag-of-a-scoped-token-covers-drive-version-sheets-and-inline-download-reads.md), ADR [0173](0173-personal-data-is-allowed-per-scoped-token-not-per-rule.md), ADR [0216](0216-privacyfence-check-policy-reports-whether-the-personal-data-scan-applies.md), ADR [0219](0219-a-scoped-token-can-let-email-and-slack-reads-return-personal-data.md), ADR [0157](0157-a-rule-can-let-personal-data-through-tools-whose-result-holds-no-row.md)
- [`auto_accept.py`](../../src/privacyfence/auto_accept.py), [`gate.py`](../../src/privacyfence/gate.py), [`confluence.py`](../../src/privacyfence/connectors/confluence.py), [`drive.py`](../../src/privacyfence/connectors/drive.py)
