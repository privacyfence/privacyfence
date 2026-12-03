# ADR 0340: Peek page HTML is read through a review card and a Peek page *Read* rule

## Status

Accepted — 2026-12-03. Implemented.

Amends ADR 0158.

## Context

Peek 0.19.0 serves a page's details (`GET /api/uploads/<slug>`) and its stored HTML
(`GET /api/uploads/<slug>/versions/<n|latest>/html`) to any API token whose account may view the
page, including pages the account does not manage. The connector could not read a page's source, so an
assistant could not revise a page it had not written. The source is content written by others and can
hold scripts and personal data.

## Decision

- **Tool and gate.** `peek_get_page_html` is a review read: a card shows the page, version and size,
  and the AI system receives the source only after approval.
- **Details endpoint, not the list.** The page is looked up with the details endpoint. `get_page` finds a
  page in the list of pages the account manages and would fail for a page the account only views.
- **Rule.** The operation is `peek.read_html`, inside the existing page *Read* verb, so a `peek.page`
  *Read* rule covers comments, stats and HTML (amends ADR 0158). A rule stored earlier keeps the
  operations it was saved with and gains the new one through the outdated-rule **Update rule** action
  (ADR 0166); nothing widens a stored rule silently.
- **Personal data.** The tool is not in `PERSONAL_DATA_READ_TOOLS`, like `peek_get_comments`: a scoped
  token's reads flag (ADR 0219, 0254, 0338) does not lift the personal-data scan for it, so an
  unattended call whose page holds personal data is denied. A later ADR can change that.
- **Size.** The returned `html` is cut to its first 100,000 characters with `truncated` true; `size_bytes`
  is the full size. The client refuses an answer over 10 MiB. The full body is read before that check:
  the server is bound to the token and a page is at most `max_upload` (2 MiB by default).
- **Scan.** The whole returned source is scanned for personal data, not only its visible text.
- **Privacy.** Nothing logs or audits page content; the client logs host and size only (ADR 0154, 0152).
- **Old servers.** A 404 with no detail from the details endpoint says the Peek server is older than
  0.19.0; a renamed page reports the new slug.

## Alternatives considered

- **Adding the tool to `PERSONAL_DATA_READ_TOOLS`.** HTML and scripts trip the detector often, the comments
  tool is not in the set, and it would widen ADR 0338's lists in several docs.
- **A staged download link.** A page is small enough to return a cut inline, as `drive_get_file_content` does.
- **`stream=True` with a capped read.** More code for no reachable gain.
- **Scanning only the visible text.** Scripts can hold data.
- **A gate of `auto`.** Page source is content, so it is `review`.
- **Reusing `get_page()`.** It is list-based and fails for pages the account only views.

## Consequences

- An assistant can read, and then republish a changed copy of, a page, but a cut copy must not be published back.
- The tool needs Peek 0.19.0 or later.
- With `pii_detection.audit_match_details` on, matched snippets reach the audit log as for every review read.
- The live QA fixture recorder does not cover the tool until the QA Peek server moves to 0.19.0.

## Verification

- `tests/unit/test_peek_client.py` (`TestGetPageDetails`, `TestGetPageHtml`), `tests/unit/connectors/test_peek_connector.py`
  (`TestGetPageHtml`), `tests/unit/policy/test_catalogue.py`, `tests/unit/policy/test_outdated.py`,
  `tests/unit/policy/test_scope_rows.py`, `tests/unit/test_auto_accept.py`.

## Related

- [`connectors/peek.py`](../../src/privacyfence/connectors/peek.py), [`peek_client.py`](../../src/privacyfence/peek_client.py)
- ADR [0158](0158-peek-rules-name-pages-and-cover-only-new-versions.md), ADR [0166](0166-a-stored-rule-is-widened-to-its-verbs-current-operations-only-by-an-explicit-confirmed-update.md), ADR [0338](0338-the-reads-flag-of-a-scoped-token-covers-drive-version-sheets-and-inline-download-reads.md)
