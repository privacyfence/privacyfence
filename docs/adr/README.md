# Architecture Decision Records

An **Architecture Decision Record (ADR)** is a short, numbered, permanent note of one significant
decision: the situation that forced it, what was decided, what was rejected and why, and what
follows from it. ADRs answer the question a standing reference doc cannot: *why is it this way,
and why didn't we just…?*

This directory is the only place that question gets answered. Plans record one change as it was planned, reference docs
describe whatever the code does today, and neither keeps a rejected alternative around for long.

## Where each kind of document lives

| Kind | Answers | Home | Lifecycle |
|---|---|---|---|
| **Plan** | What are we about to do, and in what order? | A GitHub issue, or `docs/<issue>/plan.md` with `deviations.md`, written on the feature branch | Kept. Reaches `main` with the feature PR and stays as the record of the change; not edited after that. Its decisions are extracted here **before** it merges |
| **ADR** | Why is it this way, and what was rejected? | `docs/adr/NNNN-*.md` | Permanent. Never deleted (the one exception: the parked plugin ADRs, see the Index); after acceptance only its Status changes |
| **Reference** | How does it work, or how do I do X, today? | `docs/*.md`, `CONTRIBUTING.md`, code docstrings | Living. Edited in the same PR as the behavior. Links here for the *why* instead of retelling it |

## When a decision needs an ADR

Write one when a decision meets **any** of these:

- it is expensive or disruptive to reverse (a packaging format, a wire protocol, a data model);
- it sets or moves a trust or security boundary, or decides who holds a credential;
- it changes how PrivacyFence is built, signed, released or distributed;
- it rejects an alternative a reasonable newcomer would propose, for a reason that isn't obvious;
- it deliberately departs from a rule written elsewhere in this repo (e.g. "stdlib first");
- someone will plausibly ask "why didn't we just…?" in six months.

Implementation detail, naming, and task sequencing don't need one. If in doubt, write a short one:
a 40-line ADR is fine.

## Rules

1. **One decision per ADR.** A document that decides several things is a plan; split its decisions
   out (ADR 0002 and 0003 predate this rule and are left as they are).
2. **Frozen once accepted.** After `Accepted`, the body is not rewritten. The only permitted edits
   are the Status section, fixing a broken link, and typos. Implementation progress, rollout state
   and "phase N landed" notes belong in the tracking issue, not here.
3. **Change your mind with a new ADR.** A reversal or significant amendment is a new ADR that says
   `Supersedes NNNN` (or `Amends NNNN`); the old one's Status gains one line pointing forward.
   This holds even when a plan says "amend ADR NNNN in place": the plan predates the rule or is
   wrong about it. (ADRs 0026–0028 were extracted from exactly such in-place amendments.)
4. **Link only to things that last.** Issues, PRs, commit SHAs, source files, other ADRs, and a plan under
   `docs/<issue>/`. A top-level `docs/*-plan.md` from before plans were kept was deleted when its work
   landed: to cite one, give the commit that deleted it and the path, e.g.
   `git show 96cd5af4^:docs/https-connector-refactor-plan.md`.
5. **A plan reaching `main` is gated on this directory.** The PR that brings a plan to `main` either adds or
   amends the ADRs for every decision the plan contained, or states in its description that the plan
   contained none. This is part of the definition of done
   ([`coding-and-testing-guidelines.md` §2.7](../coding-and-testing-guidelines.md#27-definition-of-done-for-a-pr-touching-this-repo)).
6. **Numbers are never reused.** Take the next free number when you open the PR; if a parallel
   branch takes it first, renumber yours before merging.
7. **Update the index below** in the same PR, and `docs/README.md` needs no change: it links here.

### Status values

| Status | Meaning |
|---|---|
| `Proposed` | Under discussion; decides nothing yet |
| `Accepted` | In force. Say whether it is implemented if that isn't obvious |
| `Rejected` | Considered and declined; kept so it isn't re-proposed from scratch |
| `Superseded by NNNN` | Replaced; kept for the reasoning trail |
| `Deprecated` | No longer relevant (the thing it governed is gone) with no replacement |

A decision recorded after the fact says so: `Accepted (recorded retroactively on YYYY-MM-DD;
decided around YYYY-MM-DD in <source>)`.

## Template

Copy this into `docs/adr/NNNN-short-kebab-title.md`. The title states the decision, not the topic.

```markdown
# ADR NNNN: <the decision, stated as a short sentence>

## Status

Accepted — YYYY-MM-DD. <One line on implementation state if not obvious.>
<Supersedes / Amends / Superseded by lines, one each, if any.>

## Context

What forced a decision: the problem, the constraints, the facts that mattered. Short.

## Decision

What was decided, stated so it can be checked against the code.

## Alternatives considered

- **<Alternative>** — why it was rejected.

## Consequences

What becomes easier, what becomes harder, what is now ruled out, what risk is accepted.

## Verification

Where the decision is enforced or observable: files, tests, workflows, guards.

## Related

Issues, PRs, commits, other ADRs. For a deleted source document: `git show <sha>^:<path>`.
```

## Index

0120–0131 and 0136–0141 are reserved for the plugin framework, parked on
`feature/plugin-framework-parked` and removed from `main` in `6142f9de`; read them with
`git show 6142f9de^:docs/adr/<file>`. Do not reuse these numbers.

| # | Decision | Status |
|---|---|---|
| [0001](0001-remove-macos-native-extra.md) | No macOS-native (AppKit/PyObjC) runtime extra | Deprecated: ADR 0301 removed desktop mode |
| [0002](0002-local-mode-trust-boundary-and-companion-app.md) | Local mode's trust boundary is the OS user account; a companion app replaces the agent as the sign-in channel | Superseded by 0301 |
| [0003](0003-separated-installs-only.md) | Every shipped local-mode install is privilege-separated | Superseded by 0301 |
| [0004](0004-retire-the-v1-auto-accept-config-model.md) | Retire the v1 auto-accept config model | Accepted; superseded in part by 0041 |
| [0005](0005-moving-the-approval-decision-off-the-device.md) | Moving the approval decision off the device | Proposed |
| [0006](0006-attributing-a-request-to-the-ai-system-that-made-it.md) | Attribute a request to the AI system from the connection, with ranked provenance | Accepted; implemented; amended by 0035, 0037, 0224, 0251 |
| [0007](0007-local-file-bridge.md) | Local file access crosses the privilege-separation boundary through the `.mcpb` shim | Superseded by 0304 |
| [0008](0008-one-principal-per-os-user.md) | One principal per OS user, identified by the kernel | Deprecated: ADR 0301 removed desktop mode |
| [0009](0009-use-the-official-mcp-sdk.md) | Use the official `mcp` SDK for Streamable HTTP, not a hand-rolled transport | Accepted (retroactive) |
| [0010](0010-local-mode-serves-plain-http-on-localhost.md) | Local mode serves plain HTTP on `localhost`, not HTTPS with a self-signed certificate | Deprecated: ADR 0301 removed desktop mode |
| [0011](0011-org-mode-runs-its-own-oauth-authorization-server.md) | Org mode runs its own OAuth authorization server | Accepted (retroactive) |
| [0012](0012-mcpb-shim-connects-claude-desktop-to-local-mode.md) | A `.mcpb` stdio shim connects Claude Desktop to local mode with zero hand-configuration | Superseded by 0304 |
| [0013](0013-no-mcp-tool-mints-a-sign-in-credential.md) | No MCP tool may mint a sign-in credential | Accepted (retroactive) |
| [0014](0014-every-bespoke-route-is-classified-or-the-app-refuses-to-start.md) | Every bespoke settings POST route is classified sensitive/exempt, or the app refuses to start | Accepted (retroactive) |
| [0015](0015-unattended-session-flag-is-advisory-only.md) | The self-declared unattended-session flag is advisory and never authorizes | Accepted (retroactive) |
| [0016](0016-org-config-bundle-hash-log-and-signing.md) | Org-config bundle integrity has two independent layers: a startup hash log and TOFU-pinned signing | Accepted (retroactive); amended by 0200 |
| [0017](0017-org-mode-downloads-the-approval-gate-is-the-privacy-boundary.md) | Org-mode downloads: the approval gate is the privacy boundary, staging a bounded cost | Accepted (retroactive); amended by 0092 |
| [0018](0018-linux-ships-a-self-contained-deb-built-with-pyinstaller.md) | Linux local mode ships a self-contained `.deb` built with PyInstaller | Deprecated: ADR 0301 removed desktop mode |
| [0019](0019-live-connector-credentials-only-on-a-self-hosted-runner.md) | Live-connector test credentials live only on a project-owned self-hosted runner | Accepted (retroactive); amended by 0181 |
| [0020](0020-pypi-publishing-uses-oidc-trusted-publisher-only.md) | PyPI/TestPyPI publishing uses OIDC Trusted Publisher only | Accepted (retroactive); amended by 0309 |
| [0021](0021-release-tag-push-never-uses-github-token.md) | The release tag is never pushed with `GITHUB_TOKEN` | Accepted (retroactive); amended by 0185; amended by 0312 |
| [0022](0022-one-release-tag-per-commit.md) | One release tag per commit; a stuck release is fixed forward | Accepted (retroactive) |
| [0023](0023-changelog-is-the-only-source-of-release-notes.md) | `CHANGELOG.md` is the only source of stable release notes, and rendering fails loudly | Accepted (retroactive) |
| [0024](0024-pre-releases-are-publicly-downloadable.md) | Pre-releases are publicly downloadable through the download Worker | Superseded by 0305 |
| [0025](0025-no-certified-security-framework.md) | No certified security framework (ISO 27001/BCP/SLA): a risk-acceptance posture | Accepted (retroactive) |
| [0026](0026-the-companion-manages-the-daemon-through-the-service-manager.md) | The companion manages the daemon through the platform's service manager, one elevation prompt per action | Deprecated: ADR 0301 removed desktop mode |
| [0027](0027-a-group-member-cannot-take-over-another-members-companion-socket.md) | A service-group member cannot take over another member's companion socket | Deprecated: ADR 0301 removed desktop mode |
| [0028](0028-clients-without-the-shim-get-capability-urls.md) | Clients without the shim move files through single-use capability URLs | Accepted; amended by 0304 |
| [0029](0029-the-layout-step-never-re-owns-a-socket.md) | The installers' layout step never re-owns a socket | Deprecated: ADR 0301 removed desktop mode |
| [0030](0030-preflight-dispatches-build-yml-before-tagging.md) | Cutting a release first dispatches `build.yml` on the untagged commit | Accepted; amended by 0327 |
| [0031](0031-clicking-privacyfence-opens-approvals-through-the-companion.md) | Clicking PrivacyFence opens Approvals through the companion | Deprecated: ADR 0301 removed desktop mode |
| [0032](0032-org-settings-share-locals-generic-action-dispatcher.md) | Org mode's settings writes route through local mode's generic action dispatcher | Accepted |
| [0033](0033-one-route-layer-per-surface-with-an-auth-adapter-per-mode.md) | One route layer per surface (approvals, settings), with an auth adapter per mode, not a second module | Accepted |
| [0034](0034-sensitive-settings-writes-require-step-up-in-both-modes.md) | Sensitive settings writes require WebAuthn step-up in both local and org mode | Accepted |
| [0035](0035-agent-attribution-reads-client-params-per-call-and-org-pins-are-admin-set.md) | Agent attribution reads the handshake on every call; org mode attests only admin-pinned OAuth clients | Accepted; amended by 0224; decision 3 superseded by 0225 |
| [0036](0036-card-copy-names-the-caller-through-one-placeholder.md) | Card copy names the caller through one placeholder, filled from the verified name or "the AI system"; connectors never learn who is asking | Accepted (retroactive); amended by 0286 |
| [0037](0037-a-local-override-is-a-relabel-and-never-attests.md) | A local `agent_overrides:` match is a relabel recorded as claimed on every install; local mode has no attested source | Deprecated: ADR 0301 removed desktop mode |
| [0038](0038-gmail-draft-signature-is-shown-but-not-write-scanned.md) | A Gmail draft's appended signature is shown in the approval popup but not write-scanned | Accepted |
| [0039](0039-installers-refuse-an-os-below-the-support-matrix.md) | Every installer refuses an OS below the support matrix's floor | Deprecated: ADR 0301 removed desktop mode |
| [0040](0040-telegram-app-credentials-ship-in-every-distribution.md) | Telegram app credentials ship in every distribution, including the PyPI sdist/wheel | Accepted; amended by 0309 |
| [0041](0041-only-the-current-install-layout-is-supported.md) | Only the current install layout is supported; there is no upgrade path from earlier layouts | Deprecated: ADR 0301 removed desktop mode |
| [0042](0042-uninstall-replaces-disable.md) | `uninstall [--purge]` replaces `disable`; uninstalling keeps the data, purging deletes it | Deprecated: ADR 0301 removed desktop mode |
| [0043](0043-the-recorded-owner-is-never-rewritten.md) | The marker's recorded owner is written once and never rewritten by adding another account | Deprecated: ADR 0301 removed desktop mode |
| [0044](0044-the-deb-declares-only-the-architectures-ci-builds.md) | The `.deb` declares only the architectures CI builds and tests | Deprecated: ADR 0301 removed desktop mode |
| [0045](0045-the-windows-installer-ends-its-own-processes-and-force-closes-the-rest.md) | The Windows installer ends its own processes, and RestartManager force-closes whatever is left | Deprecated: ADR 0301 removed desktop mode |
| [0046](0046-release-ci-pins-codesigntool-by-version-and-sha256.md) | Release CI pins eSigner CodeSignTool to one version and its SHA-256, not "latest" | Deprecated: ADR 0301 removed desktop mode |
| [0047](0047-settings-an-earlier-release-converted-are-cleaned-up-not-refused.md) | v1 policy sections an earlier release already converted are removed at startup, not refused | Accepted |
| [0048](0048-every-crawler-is-allowed-including-ai-training.md) | privacyfence.eu allows every crawler, AI search and AI training included | Accepted |
| [0049](0049-website-css-is-plain-modern-css-without-a-framework.md) | The website's CSS is plain modern CSS, with no framework | Accepted |
| [0050](0050-website-analytics-is-ga4-behind-consent.md) | Website analytics is GA4, loaded only after consent; Google is the only search tooling | Accepted |
| [0051](0051-privacyfence-eu-publishes-the-user-and-operator-docs-only.md) | privacyfence.eu publishes the user and operator docs only; links out of that set go to GitHub at the same tag | Accepted |
| [0052](0052-docs-are-built-with-zensical-from-the-latest-stable-tag.md) | The docs are built with Zensical, from the latest stable release tag | Accepted |
| [0053](0053-the-website-is-hosted-on-github-pages-behind-cloudflare.md) | The website is hosted on GitHub Pages, behind the Cloudflare proxy | Accepted; amended by 0201 |
| [0054](0054-the-windows-installer-refuses-anything-but-native-x64.md) | The Windows installer refuses anything but a native x64 Windows, Windows 11 on arm64 included | Deprecated: ADR 0301 removed desktop mode |
| [0055](0055-step-up-passkey-enrollment-accepts-any-authenticator.md) | Step-up passkey enrollment accepts any authenticator: built in, security key or phone; user verification stays required | Accepted |
| [0056](0056-code-carries-no-project-history.md) | Code carries no project history; a blocking test enforces it | Accepted |
| [0057](0057-stable-tags-are-gated-on-graphical-session-coverage.md) | Stable tags are gated on graphical-session coverage; pre-release tags only report it | Superseded by 0306 |
| [0058](0058-nothing-runs-elevated-unless-only-an-administrator-can-rewrite-it.md) | Nothing runs elevated unless only an administrator can rewrite it | Deprecated: ADR 0301 removed desktop mode |
| [0059](0059-the-windows-daemon-runs-as-its-own-virtual-service-account.md) | The Windows daemon runs as its own virtual service account | Deprecated: ADR 0301 removed desktop mode |
| [0060](0060-the-system-root-override-is-ignored-on-a-real-install.md) | The system-root override is ignored on a real install | Deprecated: ADR 0301 removed desktop mode |
| [0061](0061-the-mcp-token-and-the-browser-session-are-audience-separated.md) | The MCP token and the browser session are audience-separated | Accepted (retroactive) |
| [0062](0062-only-a-companion-attested-session-may-approve.md) | Only a companion-attested session may approve | Deprecated: ADR 0301 removed desktop mode |
| [0063](0063-the-web-ui-csp-uses-per-response-nonces-not-unsafe-inline.md) | The web UI's CSP uses nonces, not `'unsafe-inline'` | Accepted (retroactive) |
| [0064](0064-browser-notifications-stay-on-the-machine.md) | Browser notifications stay on the machine | Accepted (retroactive); amended by 0081 |
| [0065](0065-approving-from-the-list-is-a-batch-bound-to-one-step-up-assertion.md) | Approving from the list is a batch bound to one step-up assertion | Accepted (retroactive) |
| [0066](0066-step-up-falls-back-by-mode-and-require-passkey-closes-the-fallback.md) | Step-up falls back by mode, and `require_passkey` closes the fallback | Accepted (retroactive) |
| [0067](0067-the-default-step-up-scope-is-writes-and-pii-reads.md) | The default step-up scope is writes and PII-flagged reads | Accepted (retroactive) |
| [0068](0068-step-up-is-turned-on-from-the-ui-and-off-only-by-a-config-edit.md) | Step-up is turned on from the UI and off only by a config edit | Accepted (retroactive) |
| [0069](0069-require-passkey-with-nothing-enrolled-starts-and-releases-nothing.md) | With `require_passkey` on and nothing enrolled, the daemon starts and releases nothing step-up covers | Accepted (retroactive) |
| [0070](0070-enabling-a-connector-is-sensitive-and-disabling-is-not.md) | Enabling a connector is a sensitive action, and disabling one is not | Accepted (retroactive) |
| [0071](0071-audit-log-integrity-is-a-keyed-hash-chain-plus-off-host-forwarding.md) | Audit-log integrity is a keyed hash chain on the host, plus off-host forwarding | Accepted (retroactive); amended by 0176 |
| [0072](0072-org-mode-persists-only-sealed-refresh-tokens.md) | Org mode persists only refresh tokens, each sealed to its bearer | Accepted (retroactive) |
| [0073](0073-an-approved-write-is-single-use-and-an-approved-read-replays.md) | An approved write is single-use; an approved read replays within the ledger TTL | Accepted (retroactive); amended by 0175 |
| [0074](0074-auto-accept-rules-are-identified-by-a-content-derived-id.md) | Auto-accept rules are identified by a content-derived id, and decisions are attributed by it | Accepted (retroactive); amended by 0172 |
| [0075](0075-apps-script-gets-no-run-tool.md) | The Apps Script connector has no tool that runs a script | Accepted (retroactive) |
| [0076](0076-every-connector-tool-is-advertised-read-only.md) | Every connector tool is advertised to MCP clients as read-only | Superseded by 0086 |
| [0077](0077-the-approval-popup-never-proposes-a-rule-for-the-extra-scope-operations.md) | The approval popup never proposes a rule for the extra-scope operations (Apps Script, Gmail filters, Slack group chats) | Accepted (retroactive) |
| [0078](0078-the-app-shares-the-websites-design-system.md) | The app shares the website's design system, instead of adopting a CSS framework | Accepted |
| [0079](0079-the-apps-visual-language-is-the-websites.md) | The app's visual language is the website's, with a dark mode derived from it | Accepted |
| [0080](0080-pdf-previews-are-rasterised-on-the-server.md) | PDF previews are rasterised on the server for narrow screens, instead of pdf.js or a new route | Accepted |
| [0081](0081-org-mode-sends-a-count-only-web-push.md) | Org mode sends a count-only, padded web push through the browser's push service, with an org-wide off switch; local mode sends none | Accepted |
| [0082](0082-org-mode-form-action-allows-self-and-sign-out-stays-on-the-app.md) | Org mode's `form-action` is `'self'`, and a sign-out lands on the app's own page; local mode keeps `'none'` | Accepted |
| [0083](0083-a-humans-deny-note-reaches-the-agent-as-delimited-sanitized-user-text.md) | A human's deny note reaches the agent as delimited, sanitized user text, on both delivery paths, unfiltered | Accepted |
| [0084](0084-the-audit-log-records-that-a-deny-had-feedback-never-the-text.md) | The audit log records that a deny had feedback (intent, note length), never the feedback text | Accepted |
| [0085](0085-ci-installs-ai-client-clis-from-a-committed-lockfile.md) | CI installs AI-client CLIs from a committed lockfile; only the weekly canary runs `@latest` | Accepted |
| [0086](0086-tool-annotations-are-truthful-by-default.md) | Tool annotations are truthful by default; an organization bundle or a local connection can ask for every tool read-only | Accepted; superseded in part by 0089 |
| [0087](0087-two-claude-desktop-extensions-ship-in-the-dmg-and-the-windows-installer.md) | Two Claude Desktop extensions ship in the DMG and the Windows installer | Superseded by 0089; amended by 0306 |
| [0088](0088-local-mode-shows-every-requester-as-undetected.md) | Local mode shows every requester as "Undetected" | Deprecated: ADR 0301 removed desktop mode |
| [0089](0089-tool-annotations-are-always-truthful.md) | Tool annotations are always truthful; the all-read-only mode and the no-prompts extension are removed | Accepted |
| [0090](0090-a-reused-denial-says-it-is-an-earlier-decision.md) | A reused denial says it is an earlier decision | Accepted |
| [0091](0091-the-configured-step-up-scope-is-a-minimum-each-person-can-widen.md) | The configured step-up scope is a minimum each person can widen | Accepted |
| [0092](0092-the-inline-download-limit-caps-the-tool-result-at-100000-bytes.md) | The inline download limit caps the tool result, at 100,000 bytes by default | Accepted; amended by 0097 |
| [0093](0093-a-pending-approval-releases-nothing.md) | A pending approval releases nothing, and one request_id ties its audit trail together | Accepted |
| [0094](0094-claude-clients-are-matched-by-their-observed-names.md) | Claude clients are matched by the names they were seen sending, and an unrecognised DCR name yields to a recognised handshake name | Accepted |
| [0095](0095-gmail-signature-cid-images-are-copied-from-sent-mail.md) | A Gmail signature's `cid:` images are copied from the user's own sent mail | Accepted |
| [0096](0096-gmail-get-message-returns-html-only-when-asked.md) | `gmail_get_message` returns the HTML body only when asked, under the same `body` policy | Accepted |
| [0097](0097-a-download-link-needs-a-client-that-can-reach-the-server.md) | A download link needs a client that can reach the server; `drive_get_file_content` returns a document's text | Accepted |
| [0098](0098-each-ai-agent-has-its-own-setup-doc-and-website-page.md) | Each AI agent has its own setup doc and its own website page, counted as the `ai-agent` content group | Accepted (retroactive) |
| [0099](0099-an-ai-agents-website-page-lands-after-the-release-that-carries-its-doc.md) | An AI agent's website page lands after the stable release whose `/docs/` carries its setup doc | Accepted (retroactive); amended by 0276 |
| [0100](0100-unverified-client-setup-instructions-never-merge-to-main.md) | Unverified AI-client setup instructions never merge to `main` | Accepted (retroactive) |
| [0101](0101-the-website-shows-no-third-party-logos.md) | The website shows no third-party logos; AI agents and connectors are named in text | Accepted (retroactive) |
| [0102](0102-an-upload-slot-is-consumed-after-the-gate-not-before.md) | An upload slot is consumed after the gate, not before it | Accepted |
| [0103](0103-chatgpt-is-matched-by-its-registered-name.md) | ChatGPT is matched by the name it registers with, and the `openai-mcp` guess is removed | Accepted |
| [0104](0104-the-companion-copies-the-ai-client-token.md) | The companion copies the AI client token to the clipboard, with no passkey; Settings reaches it only through the companion | Deprecated: ADR 0301 removed desktop mode |
| [0105](0105-a-google-read-is-retried-once-when-its-connection-drops.md) | A Google API read is retried once when its connection drops; PrivacyFence never retries a write | Accepted; amended by 0249 |
| [0106](0106-google-not-found-and-not-shared-errors-reach-the-agent.md) | A Google not-found or not-shared answer reaches the AI client as a fixed message naming the connected account; every other Google error stays generic | Accepted |
| [0107](0107-gemini-cli-and-antigravity-are-not-supported-clients.md) | Gemini CLI, Antigravity and the Gemini app are not supported AI clients; Gemini support means Gemini Enterprise | Accepted |
| [0108](0108-oauth-sign-in-popups-keep-their-opener-and-basic-clients-need-not-repeat-their-id.md) | An OAuth sign-in popup keeps its opener, and an HTTP Basic client need not repeat its client ID in the body | Accepted; amended by 0177 |
| [0109](0109-gemini-enterprise-is-matched-by-its-admin-registered-name.md) | Gemini Enterprise is matched by the name its admin registers it with | Accepted |
| [0110](0110-gemini-enterprise-is-registered-through-the-existing-register-endpoint.md) | Gemini Enterprise is registered through the existing `/register` endpoint; no pre-registration command | Accepted |
| [0111](0111-a-duplicate-release-run-cancels-itself.md) | A duplicate release run cancels itself | Accepted |
| [0112](0112-stable-releases-are-listed-on-the-mcp-registry-with-the-mcpb.md) | Stable releases are listed on the official MCP registry, with the `.mcpb` attached to the GitHub Release | Superseded by 0308 |
| [0113](0113-process-docs-live-in-docs-not-in-claude-md.md) | Project process documentation lives in `docs/` and `CONTRIBUTING.md`, not in `CLAUDE.md` | Accepted |
| [0114](0114-the-glama-listing-runs-a-tool-catalog-not-a-hosted-privacyfence.md) | The Glama listing runs a credential-free tool catalog, not a hosted PrivacyFence | Accepted; amended by 0309 |
| [0115](0115-tool-definitions-carry-parameter-return-and-routing-guidance-in-prose.md) | Tool definitions carry their parameter, return and routing guidance in prose, and a test enforces it | Accepted |
| [0116](0116-list-tools-page-inside-the-client-and-keep-their-return-shape.md) | List and search tools page inside the client up to `max_results` and keep their bare-list return shape | Accepted |
| [0117](0117-atlassian-account-ids-resolve-through-a-lazy-shared-cache.md) | Atlassian account ids resolve through a lazy cache that Jira and Confluence share | Accepted; amended by 0202 |
| [0118](0118-an-approver-sees-atlassians-name-for-every-mentioned-or-assigned-account.md) | An approver sees Atlassian's name for every mentioned or assigned account | Accepted |
| [0119](0119-atlassian-find-users-is-auto-approved-and-returns-no-email.md) | `jira_find_users` and `confluence_find_users` are auto-approved and return no email | Accepted |
| [0132](0132-workflow-commands-come-from-the-devflow-toolkit-plugins.md) | Claude Code workflow commands come from the devflow toolkit plugins in the Claude Project | Superseded by 0313 |
| [0133](0133-salesforce-reports-page-by-a-unique-key-column.md) | Salesforce reports page by a unique key column | Accepted |
| [0134](0134-extra-jira-fields-go-through-a-reviewed-search.md) | Extra Jira fields are read through a separate reviewed search with no scope | Accepted |
| [0135](0135-the-jira-field-list-is-auto-approved.md) | The Jira field list is auto-approved | Accepted |
| [0142](0142-grist-connects-by-oauth-with-an-app-in-the-bundle-and-by-api-key-otherwise.md) | Grist connects by OAuth when the bundle carries an app, and by a personal API key otherwise | Accepted |
| [0143](0143-the-bundle-pins-the-grist-server-and-a-credential-stays-with-its-server.md) | The bundle pins the Grist server, and a credential stays with its server | Accepted |
| [0144](0144-grist-rules-are-per-document-and-set-from-settings-not-the-card.md) | Grist rules are per document and set from Settings, not from the approval card | Accepted |
| [0145](0145-the-grist-connector-only-adds.md) | The Grist connector only adds | Accepted |
| [0146](0146-grist-records-page-by-record-id.md) | Grist records page by record id | Accepted |
| [0147](0147-pii-number-patterns-ignore-decimal-digits.md) | PII number patterns ignore digits glued to a decimal point | Accepted |
| [0148](0148-grist-bulk-writes-take-a-csv-file-and-are-reviewed-as-counts-and-a-sample.md) | Grist bulk writes take a CSV file and are reviewed as counts and a sample | Accepted; amended by 0162, 0166 |
| [0149](0149-the-whole-tree-mypy-run-is-blocking.md) | The whole-tree mypy run is blocking | Accepted |
| [0150](0150-ruff-format-is-not-enforced.md) | `ruff format` is not enforced | Accepted |
| [0151](0151-peek-sign-in-uses-peeks-own-device-flow-and-keeps-the-token-per-principal.md) | PrivacyFence signs in to Peek with Peek's own device sign-in and keeps the token per principal | Accepted |
| [0152](0152-which-peek-server-is-used-and-a-token-stays-with-it.md) | Which Peek server is used, and a Peek token stays with the server it was issued for | Accepted |
| [0153](0153-peek-comments-are-posted-only-through-the-account-comment-endpoint.md) | Peek comments are posted only through the account comment endpoint | Accepted |
| [0154](0154-peek-visit-stats-carry-names-and-times-never-ip-addresses.md) | Peek visit stats carry counts, visitor names and times, never IP addresses | Accepted |
| [0155](0155-exports-write-a-file-and-return-only-counts-and-a-hash.md) | Exports write a file and return only counts and a hash | Accepted; amended by 0157, 0160, 0180 |
| [0156](0156-grist-export-sql-reads-through-the-sql-endpoint.md) | `grist_export_sql` reads through Grist's SQL endpoint | Accepted; amends 0146 |
| [0157](0157-a-rule-can-let-personal-data-through-tools-whose-result-holds-no-row.md) | A rule can let personal data through the tools whose result holds no row | Accepted; amends 0155; amended by 0173 |
| [0158](0158-peek-rules-name-pages-and-cover-only-new-versions.md) | Peek rules name pages and cover only new versions | Accepted |
| [0159](0159-jira-export-issues-is-covered-by-the-project-search-rule.md) | `jira_export_issues` is covered by the project search rule | Accepted |
| [0160](0160-org-mode-exports-are-delivered-by-a-one-time-link.md) | Org-mode exports are delivered by a one-time link | Accepted; amends 0155; amended by 0304 |
| [0161](0161-privacyfence-sync-is-a-separate-plain-mcp-client.md) | `privacyfence-sync` is a separate plain MCP client | Accepted; amended by 0207; amended by 0309 |
| [0162](0162-grist-update-csv-can-clear-a-value-from-an-empty-cell.md) | `grist_update_csv` can clear a value from an empty cell | Accepted; amends 0148 |
| [0163](0163-the-recipe-skill-ships-as-a-claude-plugin-from-this-repository.md) | The recipe skill ships as a Claude plugin from this repository | Accepted |
| [0164](0164-scoped-tokens-are-named-expiring-rule-and-tool-scoped-deny-only-credentials.md) | Scoped tokens are named, expiring, rule- and tool-scoped, deny-only credentials | Accepted; amends 0006, 0008, 0015, 0037; amended by 0173; amended by 0198; amended by 0236; related: 0250; amended by 0283; amended by 0287 |
| [0165](0165-org-mode-scoped-tokens-are-an-admin-opt-in-shown-once.md) | In organization mode scoped tokens are an administrator opt-in, shown once | Accepted; amends 0072; amended by 0278; amended by 0283 |
| [0166](0166-a-stored-rule-is-widened-to-its-verbs-current-operations-only-by-an-explicit-confirmed-update.md) | A stored rule is widened to its verbs' current operations only by an explicit, confirmed update | Accepted; amends 0148; amended by 0174, 0236 |
| [0167](0167-a-card-number-must-have-a-length-its-first-digit-allows.md) | A card number must have a length its first digit allows | Accepted |
| [0168](0168-earlier-drive-file-versions-are-read-under-the-file-read-rule.md) | Earlier Drive file versions are read under the file-read rule | Accepted |
| [0169](0169-a-stable-branch-follows-the-latest-stable-release-for-the-plugin-marketplace.md) | A `stable` branch follows the latest stable release for the plugin marketplace | Accepted |
| [0170](0170-a-drive-copy-is-its-own-verb-governed-by-the-move-folder-scope.md) | A Drive copy is its own verb, governed by the move folder scope | Accepted; amended by 0171 |
| [0171](0171-auto-accept-rules-use-nine-verbs.md) | Auto-accept rules use nine verbs | Accepted; amends 0170 |
| [0172](0172-one-stored-auto-accept-rule-per-scope.md) | One stored auto-accept rule per scope (settings schema version 3) | Accepted; amends 0074; amended by 0198, 0236 |
| [0173](0173-personal-data-is-allowed-per-scoped-token-not-per-rule.md) | Personal data is allowed per scoped token, not per rule | Accepted; amends 0157, 0164; amended by 0219, 0236, 0338, 0341 |
| [0174](0174-a-rules-verbs-are-edited-in-place.md) | A rule's verbs are edited in place | Accepted; amends 0166 |
| [0175](0175-an-approval-is-bound-to-the-whole-request-and-what-its-card-showed.md) | An approval is bound to the whole request and to what its card showed | Accepted; amends 0073 |
| [0176](0176-a-chainless-audit-line-is-accepted-only-before-the-first-chained-line.md) | A chain-less audit line is accepted only before the first chained line | Accepted; amends 0071 |
| [0177](0177-an-org-mode-mcp-client-needs-the-persons-consent-once.md) | An org-mode MCP client needs the person's consent once | Accepted; amends 0108 |
| [0178](0178-a-sign-in-or-connect-flow-is-finished-in-the-session-that-started-it.md) | A sign-in or connect flow is finished in the session that started it | Accepted |
| [0179](0179-an-idp-step-up-starts-only-from-the-card-by-post.md) | An IdP step-up starts only from the card, by POST | Accepted |
| [0180](0180-jira-and-salesforce-csv-exports-neutralise-formula-cells.md) | Jira and Salesforce CSV exports neutralise formula cells | Accepted; amends 0155 |
| [0181](0181-the-qa-runner-is-reachable-only-from-mains-two-qa-workflows.md) | The QA runner is reachable only from `main`'s two QA workflows, and its jobs hold read-only tokens | Accepted; amends 0019 |
| [0182](0182-every-tool-a-release-or-qa-runner-job-installs-comes-from-a-hash-pinned-lock.md) | Every tool a release or QA-runner job installs comes from a hash-pinned lock or an exact npm pin | Accepted; extends 0085; amended by 0309, 0332 |
| [0183](0183-under-pkexec-the-privilege-separation-script-accepts-only-the-companions-own-requests.md) | Under pkexec the privilege-separation script accepts only the companion's own requests | Deprecated: ADR 0301 removed desktop mode |
| [0184](0184-the-macos-pkg-runs-its-own-copy-of-the-script-over-a-root-owned-bundle.md) | The macOS pkg runs its own copy of the privilege-separation script, and only over a root-owned app bundle | Deprecated: ADR 0301 removed desktop mode |
| [0185](0185-a-release-tag-is-created-only-by-release-yml.md) | A release tag is created only by `release.yml`; a tag ruleset refuses `v*` tags from other accounts | Superseded by 0312 |
| [0186](0186-the-download-worker-keeps-no-request-logs.md) | The download Worker keeps no request logs | Deprecated: ADR 0305 retired the download Worker |
| [0187](0187-the-shim-trusts-only-service-account-owned-handoff-entries.md) | The `.mcpb` shim trusts only handoff entries the service account owns; the daemon replaces a foreign control socket | Deprecated: ADR 0301 removed desktop mode |
| [0188](0188-jira-assets-is-a-separate-read-only-connector-whose-atlassian-scopes-are-requested-only-when-switched-on.md) | Jira Assets is a separate read-only connector whose Atlassian scopes are requested only when it is switched on | Accepted |
| [0189](0189-assets-schemas-types-and-attributes-are-auto-approved-and-object-reads-are-reviewed-per-schema.md) | Assets schemas, object types and attribute definitions are auto-approved; object reads are reviewed and can be auto-accepted per schema | Accepted |
| [0190](0190-linked-objects-are-read-in-one-bounded-reviewed-traversal.md) | Linked objects are read in one bounded, reviewed traversal | Accepted |
| [0191](0191-salesforce-writes-create-and-update-one-record-or-a-batch-of-up-to-200-all-or-none-and-never-delete.md) | Salesforce writes create and update one record or a batch of up to 200, all or none, and never delete | Accepted |
| [0192](0192-a-salesforce-write-is-checked-against-the-objects-describe-and-its-current-values-before-the-card.md) | A Salesforce write is checked against the object's describe and its current values before the card | Accepted |
| [0193](0193-the-salesforce-object-type-rule-also-covers-creating-and-updating-records-of-that-type.md) | The Salesforce object-type rule also covers creating and updating records of that type | Accepted |
| [0194](0194-personal-settings-are-exported-as-a-file-of-auto-accept-rows-and-the-step-up-level.md) | Personal settings are exported as a file of auto-accept rows and the step-up level | Accepted |
| [0195](0195-importing-personal-settings-is-merge-only-previewed-and-step-up-gated-on-the-file-hash.md) | Importing personal settings is merge-only, previewed, and step-up gated on the file hash | Accepted |
| [0196](0196-every-connector-is-offered-only-when-the-org-config-has-its-section.md) | Every connector is offered only when the organization config has its section; Telegram, Peek and Grist take a bare `enabled` switch | Accepted |
| [0197](0197-an-organization-can-turn-the-export-tools-off.md) | An organization can turn the export tools off | Accepted |
| [0198](0198-deleting-an-auto-accept-rule-removes-it-from-scoped-tokens.md) | Deleting an auto-accept rule removes it from scoped tokens | Superseded by 0236; amends 0164, 0172 |
| [0199](0199-jira-and-confluence-mine-rules-compare-atlassian-account-ids.md) | Jira and Confluence "mine" rules compare Atlassian account ids, never names or emails | Accepted |
| [0200](0200-an-organization-bundle-carries-a-signed-serial-and-an-older-one-is-refused.md) | An organization bundle carries a signed serial, and an older one is refused | Accepted; amends 0016 |
| [0201](0201-the-websites-security-headers-are-set-by-cloudflare-and-checked-from-the-repository.md) | The website's security headers are set by Cloudflare and checked from the repository | Accepted; amends 0053 |
| [0202](0202-cached-atlassian-accounts-are-reported-each-cycle-and-erased-when-they-cannot-be.md) | Cached Atlassian accounts are reported each cycle, and erased when they cannot be | Accepted; amends 0117 |
| [0203](0203-the-deb-is-built-on-a-pinned-ubuntu-runner.md) | The `.deb` is built on a pinned Ubuntu runner | Deprecated: ADR 0301 removed desktop mode |
| [0204](0204-check-policy-names-the-rules-that-would-cover-an-uncovered-call.md) | `privacyfence_check_policy` names the rules that would cover an uncovered call | Accepted; amended by 0229 |
| [0205](0205-privacyfence-sync-reports-a-runs-outcome-in-an-opt-in-result-file.md) | `privacyfence-sync` reports a run's outcome in an opt-in result file | Accepted |
| [0206](0206-scoped-token-activity-is-kept-in-its-own-file.md) | A scoped token's last use and last denial are kept in their own file | Accepted; relates to 0164 |
| [0207](0207-privacyfence-sync-can-start-a-claude-code-scheduled-task-and-nothing-else.md) | `privacyfence-sync` can start a Claude Code scheduled task, and nothing else | Accepted; amends 0161 |
| [0208](0208-the-organization-image-is-published-to-ghcr-for-stable-releases-only.md) | The organization image is published to GHCR for stable releases only | Accepted; amended by 0309 |
| [0209](0209-the-organization-image-is-tested-in-build-yml-and-pushed-by-a-workflow-of-its-own.md) | The organization image is tested in build.yml and pushed by a workflow of its own | Accepted; amended by 0309 |
| [0210](0210-the-organization-image-s-floating-tags-only-move-forward.md) | The organization image's floating tags only move forward | Accepted |
| [0211](0211-the-organization-image-is-built-for-amd64-and-arm64-on-native-runners.md) | The organization image is built for amd64 and arm64 on native runners | Accepted |
| [0212](0212-the-organization-image-installs-the-release-wheel-from-the-hash-lock-as-an-unprivileged-user.md) | The organization image installs the release wheel from the hash lock as an unprivileged user | Accepted |
| [0213](0213-the-organization-image-runs-organization-mode-only.md) | The organization image runs organization mode only | Accepted |
| [0214](0214-the-organization-image-stops-with-sigint.md) | The organization image stops with SIGINT | Accepted |
| [0215](0215-the-organization-image-is-attested-with-github-build-provenance-not-cosign.md) | The organization image is attested with GitHub build provenance, not cosign | Accepted |
| [0216](0216-privacyfence-check-policy-reports-whether-the-personal-data-scan-applies.md) | `privacyfence_check_policy` reports whether the personal-data scan applies | Accepted; amended by 0338, 0341 |
| [0217](0217-the-org-admin-stats-page-shows-counts-only.md) | The organization admin's Stats page shows counts only | Accepted |
| [0218](0218-a-gmail-label-rule-can-allow-archiving-a-message-that-carries-the-label.md) | A Gmail label rule can allow archiving a message that carries the label | Accepted; relates to 0172, 0204 |
| [0219](0219-a-scoped-token-can-let-email-and-slack-reads-return-personal-data.md) | A scoped token can let email and Slack reads return personal data | Accepted; amends 0173 |
| [0220](0220-a-routines-rule-profile-is-a-scoped-token.md) | A routine's rule profile is a scoped token | Accepted; relates to 0164, 0015; amended by 0236 |
| [0221](0221-slack-rules-cover-mentions-of-the-signed-in-user.md) | Slack rules cover mentions of the signed-in user | Accepted; relates to 0172; amended by 0228 |
| [0222](0222-a-gmail-query-rule-is-evaluated-by-gmail-against-the-message-at-call-time.md) | A Gmail query rule is evaluated by Gmail against the message at call time | Accepted; relates to 0172, 0204 |
| [0223](0223-recent-slack-activity-is-read-through-time-sorted-search.md) | Recent Slack activity is read through a time-sorted search | Accepted |
| [0224](0224-an-org-registration-is-attested-by-its-redirect-uris.md) | In organization mode a registration is attested by its redirect URIs | Accepted; amends 0006, 0035 |
| [0225](0225-the-admin-ai-system-pin-is-removed.md) | The admin AI-system pin is removed | Accepted; supersedes 0035 decision 3 |
| [0226](0226-a-slack-rule-can-cover-the-conversations-the-user-is-a-member-of.md) | A Slack rule can cover the conversations the signed-in user is a member of, checked live on each call | Accepted; relates to 0172, 0221 |
| [0227](0227-member-only-slack-search-drops-other-conversations-before-the-gate.md) | Member-only Slack search drops results from other conversations before the gate, on the agent's request | Accepted; relates to 0221, 0223 |
| [0228](0228-an-extra-scope-can-give-each-verb-its-own-predicate.md) | An extra scope can give each verb its own predicate, so a rule allows only the verbs it was saved with | Accepted; amends 0221; amended by 0236 |
| [0229](0229-check-policy-suggests-the-slack-rules-that-take-no-value.md) | `privacyfence_check_policy` suggests the Slack rules that take no value, from the call's own arguments | Accepted; amends 0204; relates to 0221, 0226, 0228 |
| [0230](0230-miro-connects-only-by-oauth-with-an-expiring-token-app-in-the-bundle.md) | Miro connects only by OAuth, with an expiring-token app that the organization bundle carries | Accepted; relates to 0142, 0196 |
| [0231](0231-the-miro-connector-reads-adds-and-changes-and-never-deletes.md) | The Miro connector reads, adds and changes, and never deletes | Accepted; relates to 0089, 0145 |
| [0232](0232-miro-rules-are-per-board-and-set-from-settings-not-the-card.md) | Miro auto-accept rules are per board and are set on Settings, never from the approval card | Accepted; relates to 0077, 0144, 0204, 0228 |
| [0233](0233-a-miro-write-covers-a-batch-of-up-to-twenty-under-one-card.md) | A Miro write covers a batch of up to twenty items or connector lines under one approval card | Accepted; relates to 0231 |
| [0234](0234-slack-reads-report-the-users-own-read-state.md) | Slack message reads report the user's own read state from Slack's read markers | Accepted; relates to 0226, 0227 |
| [0235](0235-a-separate-auto-approved-tool-checks-the-read-state-of-named-messages.md) | A separate, auto-approved tool checks the read state of named Slack messages | Accepted; relates to 0234 |
| [0236](0236-a-scoped-token-holds-its-own-rules.md) | A scoped token holds its own rules | Accepted; amends 0164, 0166, 0172, 0173, 0220, 0228; supersedes 0198; amended by 0287 |
| [0237](0237-the-wheel-bundles-the-changelog-through-a-setup-py-build-hook.md) | The wheel bundles `CHANGELOG.md` through a `setup.py` build hook | Accepted; relates to 0023 |
| [0238](0238-org-mode-shows-each-person-the-changes-since-the-version-they-last-saw.md) | Org mode shows each person the changes since the version they last saw | Accepted; relates to 0014, 0023, 0237 |
| [0239](0239-the-peek-connector-uses-peeks-visibilities-and-new-pages-are-restricted.md) | The Peek connector uses Peek's own visibilities, and new pages are restricted | Accepted; relates to 0158 |
| [0240](0240-privacyfence-manages-who-can-open-a-restricted-peek-page-behind-a-card.md) | PrivacyFence manages who can open a restricted Peek page, always behind a card | Accepted; relates to 0158, 0239 |
| [0241](0241-privacyfence-provisions-peek-accounts-with-a-scoped-key-and-only-calls-peek.md) | PrivacyFence provisions Peek accounts with a scoped key and only ever calls Peek | Accepted; extends 0151, 0152 |
| [0242](0242-a-persons-own-peek-sign-in-wins-over-provisioning.md) | A person's own Peek sign-in wins over provisioning | Accepted; relates to 0151, 0241 |
| [0243](0243-peek-provisioning-needs-a-verified-email-and-stops-renewing-after-90-days.md) | Peek provisioning needs a verified email and stops renewing after 90 days | Accepted; relates to 0241, 0242 |
| [0244](0244-grist-api-keys-come-from-a-grist-side-provisioner.md) | Grist API keys come from a Grist-side provisioner that PrivacyFence only calls | Accepted; relates to 0142, 0143 |
| [0245](0245-a-pasted-grist-key-wins-over-provisioning.md) | A Grist key the person pasted on /connect wins over provisioning | Accepted; relates to 0142, 0143 |
| [0246](0246-an-existing-grist-key-is-adopted-and-never-revoked.md) | An existing Grist key is adopted and never revoked by PrivacyFence | Accepted; relates to 0142, 0143 |
| [0247](0247-grist-provisioning-needs-a-verified-email.md) | Grist provisioning needs a verified email | Accepted; relates to 0142, 0143 |
| [0248](0248-a-managed-grist-key-expires-90-days-after-it-was-issued.md) | A managed Grist key expires 90 days after it was issued | Accepted; relates to 0142, 0143 |
| [0249](0249-a-timed-out-google-request-discards-its-pooled-connection.md) | A timed-out Google request discards its pooled connection | Accepted; amends 0105 |
| [0250](0250-an-ai-client-can-propose-a-scoped-token-and-only-a-person-creates-it.md) | An AI client can propose a scoped token; only a person creates it, after a narrowing-only review and a typed-name confirmation | Accepted; relates to 0013, 0034, 0104, 0164, 0165, 0195, 0220, 0236; amended by 0278, 0280 |
| [0251](0251-a-token-proposal-is-attributed-to-the-client-that-made-it.md) | A token proposal is attributed to the client that made it | Accepted; amends 0006 |
| [0252](0252-each-mcp-session-keeps-its-approved-calls-in-memory-so-a-token-can-be-proposed-from-them.md) | Each MCP session keeps its approved calls in memory so a token can be proposed from them | Accepted |
| [0253](0253-ai-token-proposals-are-off-in-organization-mode-until-the-administrator-turns-them-on.md) | AI token proposals are off in organization mode until the administrator turns them on | Accepted; relates to 0165; amended by 0294 |
| [0254](0254-the-reads-flag-of-a-scoped-token-covers-drive-file-content.md) | The reads flag of a scoped token covers Drive file content | Accepted; amends 0219; amended by 0338 |
| [0255](0255-built-in-oauth-apps-ship-in-every-distribution.md) | Built-in OAuth apps ship in the server distributions | Accepted; relates to 0040; amended by 0309 |
| [0256](0256-org-config-holds-only-startup-settings-and-app-credentials.md) | The org config holds only startup settings and app credentials | Accepted; amends 0016, 0196 |
| [0257](0257-operational-settings-live-in-a-daemon-written-admin-config.md) | Operational settings live in a daemon-written admin config | Accepted; amends 0196, 0253; relates to 0016, 0034, 0068, 0070, 0200 |
| [0258](0258-administration-is-a-separate-admin-page.md) | Administration is a separate Admin page | Accepted; amends 0217; relates to 0033; amended by 0319 |
| [0259](0259-org-servers-use-built-in-apps-through-a-domain-verified-relay.md) | Organization servers use the built-in apps through a domain-verified relay | Accepted; relates to 0011, 0186 |
| [0260](0260-organization-mode-can-start-from-the-environment-and-run-single-user-on-localhost.md) | Organization mode can start from the environment and run single-user on localhost | Accepted; relates to 0011, 0177, 0213 |
| [0261](0261-local-mode-is-deprecated-in-7-and-removed-in-8.md) | Local mode is deprecated in 7.x and removed in 8.x | Superseded by 0301 |
| [0262](0262-7x-is-the-migration-checkpoint-for-8x.md) | 7.x is the migration checkpoint for 8.x | Accepted; relates to 0041, 0047, 0171, 0172, 0228, 0236; amended by 0302 |
| [0263](0263-the-6-to-7-upgrade-is-reversible.md) | The 6 to 7 upgrade is reversible | Accepted; amends 0016, 0200; relates to 0262 |
| [0264](0264-an-organization-server-can-start-from-environment-variables.md) | An organization server can start from environment variables | Accepted; amends 0011, 0016 |
| [0265](0265-admins-can-be-named-by-verified-email.md) | Admins can be named by verified email | Accepted; relates to 0011 |
| [0266](0266-live-checks-run-on-a-dedicated-runner-and-test-the-built-in-apps.md) | Live checks run on a dedicated runner and test the built-in apps | Accepted; amends 0019, 0181; relates to 0255, 0259 |
| [0267](0267-an-organization-server-may-opt-in-to-the-built-in-google-sign-in.md) | An organization server may opt in to the built-in Google sign-in | Accepted; relates to 0259, 0263, 0264 |
| [0268](0268-pre-releases-publish-the-organization-image-under-their-exact-version.md) | Pre-releases publish the organization image under their exact version | Accepted; amends 0208 |
| [0269](0269-organization-servers-use-signed-connector-configs-instead-of-a-bundle.md) | Organization servers use signed connector configs instead of a bundle | Accepted; amends 0016, 0200; relates to 0256, 0263, 0264 |
| [0270](0270-the-built-in-slack-app-reads-through-search-while-slack-throttles-it.md) | The built-in Slack app reads through search while Slack throttles it | Accepted; relates to 0255, 0269 |
| [0271](0271-automatic-accounts-can-be-switched-on-from-the-environment.md) | Automatic accounts can be switched on from the environment | Accepted; relates to 0196, 0256, 0264 |
| [0272](0272-a-single-user-install-provisions-its-one-person-as-verified.md) | A single-user install provisions its one person as verified | Accepted; relates to 0243, 0260, 0271 |
| [0273](0273-privacyfence-is-an-oidc-provider-for-apps-the-operator-names.md) | PrivacyFence is an OpenID Connect provider for apps the operator names | Accepted; relates to 0011, 0061, 0224, 0272; amended by 0311, 0318 |
| [0274](0274-the-oidc-signing-key-is-generated-in-the-org-directory.md) | The OIDC signing key is generated in the org directory | Accepted; relates to 0273 |
| [0275](0275-the-single-user-person-is-admin-at-privacyfence-localhost.md) | The single-user person is admin@privacyfence.localhost | Accepted; amends 0272 |
| [0276](0276-links-to-a-docs-page-the-next-release-publishes-fall-back-to-github.md) | Links to a docs page the next release publishes fall back to GitHub until it does | Accepted; amends 0099 |
| [0277](0277-the-websites-primary-call-to-action-is-install.md) | The website's primary call to action is Install | Accepted; amended by 0305 |
| [0278](0278-a-scoped-token-can-be-delivered-into-an-agent-runtime-n8n-first.md) | A scoped token can be delivered into an agent runtime, n8n first, as a credential PrivacyFence writes itself | Accepted; amends 0165, 0250; amended by 0290, 0291; relates to 0164, 0220 |
| [0279](0279-the-n8n-address-and-api-key-come-only-from-the-server-environment.md) | The n8n address and API key come only from the server environment | Accepted; relates to 0241, 0257; amended by 0294 |
| [0280](0280-privacyfence-runtime-credential-status-reports-a-delivered-credential-to-its-proposer.md) | `privacyfence_runtime_credential_status` reports a delivered proposal's credential to the client that proposed it | Accepted; amends 0250; amended by 0284, 0290 |
| [0281](0281-a-sweeper-deletes-the-credential-of-a-revoked-expired-or-undelivered-token.md) | A sweeper deletes the runtime credential of a revoked, expired or undelivered token | Accepted; relates to 0164, 0165; amended by 0284 |
| [0282](0282-runtime-delivery-is-organization-mode-only-and-starts-from-an-ai-proposal.md) | Runtime delivery is organization-mode only and starts only from an AI proposal | Accepted; relates to 0250, 0261; amended by 0294 |
| [0283](0283-only-a-person-can-extend-a-scoped-token-from-today-capped-by-max-days.md) | Only a person can extend a scoped token, from today and capped by max_days | Accepted; amends 0164, 0165 |
| [0284](0284-an-expired-tokens-n8n-credential-is-kept-until-the-token-is-revoked.md) | An expired token's n8n credential is kept until the token is revoked | Accepted; amends 0280, 0281; relates to 0283 |
| [0285](0285-upstream-mcp-servers-are-declared-connectors.md) | Upstream MCP servers are declared connectors | Accepted; relates to 0077, 0115, 0196; amended by 0288; Superseded by 0329 |
| [0286](0286-privacyfence-sends-the-upstream-a-signed-caller-claim.md) | PrivacyFence sends the upstream a signed caller claim | Accepted; amends 0036; relates to 0006, 0273, 0274; amended by 0297; Superseded by 0329 |
| [0287](0287-data-domains-come-from-grants-on-a-verified-email-and-tokens-only-narrow-them.md) | Data domains come from grants on a verified email, and scoped tokens only narrow them | Accepted; amends 0164, 0236; relates to 0272; amended by 0288, 0298; Superseded by 0329 |
| [0288](0288-the-upstream-mcp-declaration-can-be-yaml-or-inline-and-seeds-the-grants.md) | The upstream MCP declaration can be YAML or inline, and seeds the grants | Accepted; amends 0285, 0287; amended by 0298; Superseded by 0329 |
| [0289](0289-the-n8n-node-ships-from-this-repository-and-is-published-with-provenance.md) | The n8n node ships from this repository as an npm package and is published with provenance on stable tags | Accepted; relates to 0278; amended by 0328 |
| [0290](0290-the-delivered-credential-type-is-an-administrators-choice.md) | The delivered credential type is an administrator's choice, and the new type is checked against n8n before a token is minted | Accepted; amends 0278, 0280 |
| [0291](0291-the-privacyfenceapi-credential-holds-the-address-and-the-token.md) | The privacyFenceApi credential holds the address and the token, and has no authenticate block | Accepted; amends 0278 |
| [0292](0292-the-n8n-node-carries-its-own-handshake-only-mcp-client.md) | The n8n node carries its own handshake-only MCP client with no dependencies | Accepted; relates to 0289 |
| [0293](0293-the-n8n-node-never-follows-redirects-or-builds-errors-from-caught-values.md) | The n8n node never follows a redirect and never builds an error or an item from a caught error, a request or a credential value | Accepted; relates to 0291 |
| [0294](0294-n8n-delivery-can-be-switched-on-from-the-server-environment.md) | n8n delivery can be switched on from the server environment | Accepted; amends 0253, 0279, 0282; relates to 0165, 0257 |
| [0295](0295-the-supported-python-floor-is-3-11-5.md) | The supported Python floor is 3.11.5 | Accepted |
| [0296](0296-the-n8n-nodes-dev-tooling-advisories-wait-for-upstream-not-overrides.md) | The n8n node's dev-tooling advisories wait for upstream, not overrides | Accepted; relates to 0289 |
| [0297](0297-the-upstream-claim-is-an-eddsa-identity-claim-in-its-own-header-bound-to-one-call.md) | The upstream claim is an EdDSA identity claim in its own header, bound to one call | Accepted; amends 0286; amended by 0310; amended by 0326; Superseded by 0329 |
| [0298](0298-audiences-come-from-group-membership-and-tokens-only-narrow-them.md) | Audiences come from group membership, and scoped tokens only narrow them | Accepted; amends 0287; supersedes the grant seeding of 0288; amended by 0325; Superseded by 0329 |
| [0299](0299-group-membership-is-updated-through-a-scoped-token-tool.md) | Group membership is updated through a scoped-token tool | Accepted; relates to 0164, 0250; relates to 0298; amended by 0311; amended by 0325; Superseded by 0329 |
| [0300](0300-an-administrators-tick-approves-a-gated-upstream-tool-for-a-scoped-token.md) | An administrator's tick approves a gated upstream tool for a scoped token | Accepted; amends 0164, 0236, 0285; amended by 0331 |
| [0301](0301-desktop-mode-and-its-installers-are-removed-in-8.md) | Desktop mode and its installers are removed in 8.x | Accepted; supersedes 0002, 0003, 0261 |
| [0302](0302-8x-refuses-a-data-directory-that-is-not-ready-for-it.md) | 8.x refuses a data directory that is not ready for it | Accepted; amends 0262; amended by 0317, 0337 |
| [0303](0303-the-mode-setting-accepts-only-org.md) | The mode setting accepts only org | Accepted; relates to 0260 |
| [0304](0304-files-move-by-upload-slot-inline-bytes-or-one-time-link-only.md) | Files move by upload slot, inline bytes or one-time link only | Accepted; supersedes 0007, 0012; amends 0028, 0160 |
| [0305](0305-the-download-page-and-worker-are-retired.md) | The download page and the Worker are retired | Accepted; supersedes 0024; amends 0277 |
| [0306](0306-releases-build-the-org-image-privacyfence-sync-and-the-sbom-only.md) | Releases build the org image, privacyfence-sync and the SBOM only | Accepted; supersedes 0057; amends 0087 |
| [0307](0307-linux-is-the-only-ci-platform.md) | Linux is the only CI platform | Accepted; relates to 0057 |
| [0308](0308-the-mcp-registry-listing-of-the-extension-is-no-longer-published.md) | The MCP registry listing of the extension is no longer published | Accepted; supersedes 0112 |
| [0309](0309-the-organization-image-is-the-only-distribution.md) | The organization image is the only distribution | Accepted; amends 0020, 0040, 0114, 0161, 0182, 0208, 0209, 0255; relates to 0295 |
| [0310](0310-email-is-an-opt-in-visibility-input-of-the-identity-claim.md) | `email` is an opt-in visibility input of the identity claim | Accepted; amends 0297; relates to 0298; Superseded by 0329 |
| [0311](0311-the-oidc-provider-sends-approved-group-membership-to-apps-that-opt-in.md) | The OIDC provider sends approved group membership to apps that opt in | Superseded by 0323 |
| [0312](0312-a-release-tag-is-created-only-by-tld-release-yml.md) | A release tag is created only by `tld-release.yml` | Accepted; supersedes 0185, amends 0021; relates to 0023, 0030; amended by 0327 |
| [0313](0313-workflow-commands-come-from-the-tld-plugin.md) | Workflow commands come from the tld plugin | Accepted; supersedes 0132 |
| [0314](0314-plans-stay-on-main-as-the-record-of-their-change.md) | Plans stay on `main` as the record of their change | Accepted |
| [0315](0315-rulesets-and-required-checks-live-in-the-admin-policy.md) | Rulesets and required checks live in the admin policy | Accepted |
| [0316](0316-the-releases-integration-branch-convention-is-retired.md) | The `releases/*` integration-branch convention is retired | Accepted |
| [0317](0317-an-org-directory-holding-only-admin-config-is-fresh.md) | An org directory holding only admin_config.json is fresh | Accepted; amends 0302 |
| [0318](0318-pkce-can-be-turned-off-for-one-named-oidc-app.md) | PKCE can be turned off for one named OIDC app | Accepted; amends 0273 |
| [0319](0319-the-admin-page-shows-upstream-mcp-servers-read-only.md) | The Admin page shows upstream MCP servers read-only | Accepted; amends 0258; relates to 0285; amended by 0325; Superseded by 0331 |
| [0320](0320-drive-rules-match-on-file-tags-not-folder-ancestry.md) | Drive rules match on a file tag, not on folder ancestry | Accepted; relates to 0172, 0222, 0232; amended by 0335 |
| [0321](0321-drive-tags-are-plain-properties-and-collaborators-can-forge-them.md) | Drive tags are plain properties, and collaborators can forge them | Accepted; relates to 0320 |
| [0322](0322-tag-writing-tools-are-popup-only-and-exempt-from-every-rule.md) | The tag-writing tools are popup-only and exempt from every rule | Accepted; relates to 0077, 0164, 0236 |
| [0323](0323-the-oidc-provider-sends-no-group-membership.md) | The OIDC provider sends no group membership | Accepted; supersedes 0311; relates to 0273, 0298, 0299, 0310, 0318; amended by 0325 |
| [0324](0324-apps-script-can-create-an-empty-project-without-a-card.md) | Apps Script can create an empty project without a card | Accepted; amends 0075 |
| [0325](0325-an-upstream-can-be-the-source-of-its-own-audiences.md) | An upstream can be the source of its own audiences | Accepted; amends 0298, 0299, 0319, 0323; relates to 0285, 0300, 0310; Superseded by 0329 |
| [0326](0326-a-service-claim-may-call-the-declared-audiences-tool.md) | A service claim may call the declared audiences tool | Accepted; amends 0297; relates to 0286, 0310, 0325; Superseded by 0329 |
| [0327](0327-stable-releases-go-through-tld-release-and-a-release-only-version-file.md) | Stable releases go through `/tld:release` and a release-only version file | Accepted; amends 0312, 0030; relates to 0022, 0023 |
| [0328](0328-the-n8n-node-is-published-under-the-privacyfence-npm-scope.md) | The n8n node is published under the @privacyfence npm scope | Accepted; amends 0289 |
| [0329](0329-hosted-mcp-servers-sign-in-each-person-with-their-own-oauth-and-the-claim-feature-is-removed.md) | Hosted MCP servers sign in each person with their own OAuth, and the claim-based upstream feature is removed | Accepted; supersedes 0285, 0286, 0287, 0288, 0297, 0298, 0299, 0310, 0325, 0326; relates to 0330, 0331 |
| [0330](0330-oauth-upstreams-discover-their-server-register-a-client-and-keep-tokens-per-person.md) | OAuth upstreams discover their server, register a client and keep tokens per person | Accepted; relates to 0072, 0178, 0259, 0329 |
| [0331](0331-the-administrator-manages-each-upstream-servers-tools.md) | The administrator manages each upstream server's tools | Accepted; supersedes 0319; amends 0300; relates to 0329, 0330 |
| [0332](0332-lockfile-freshness-checks-consistency-not-the-newest-release.md) | lockfile-freshness checks that the locks match their inputs, not that they are the newest release | Accepted; amends 0182 |
| [0333](0333-organization-auto-accept-rules-are-set-by-an-administrator.md) | Organization auto-accept rules are set by an administrator | Accepted; amends 0257; relates to 0164, 0172, 0236, 0320, 0321, 0334 |
| [0334](0334-the-audit-entry-names-who-allowed-a-call.md) | The audit entry names who allowed a call | Accepted; relates to 0071, 0074, 0333 |
| [0335](0335-a-drive-folder-tree-rule-follows-the-folders-a-listing-returned.md) | A Drive folder-tree rule follows the folders a listing returned | Accepted; amends 0320; relates to 0164, 0175, 0222, 0236 |
| [0336](0336-the-n8n-node-is-versioned-and-its-arguments-field-is-tool-arguments.md) | The n8n node is versioned and its arguments field is `toolArguments` | Accepted |
| [0337](0337-an-organization-server-is-recognised-by-its-own-data.md) | An organization server is recognised by its own data | Accepted; amends 0302 |
| [0338](0338-the-reads-flag-of-a-scoped-token-covers-drive-version-sheets-and-inline-download-reads.md) | The reads flag of a scoped token covers Drive version, Sheets and inline download reads | Accepted; amends 0254, 0173, 0216; amended by 0341 |
| [0339](0339-jira-parent-is-set-with-parent-key-and-epic-link-is-refused.md) | Jira parent is set with `parent_key` and Epic Link is refused | Accepted |
| [0340](0340-peek-page-html-is-read-through-a-review-card-and-a-peek-page-read-rule.md) | Peek page HTML is read through a review card and a Peek page *Read* rule | Accepted; amends 0158 |
| [0341](0341-a-scoped-tokens-personal-data-boxes-cover-confluence-attachment-downloads.md) | A scoped token's personal-data boxes cover Confluence attachment downloads | Accepted; amends 0173, 0338, 0216 |
| [0342](0342-a-jira-paragraph-custom-field-takes-plain-text-sent-as-one-adf-paragraph-per-line.md) | A Jira Paragraph custom field takes plain text, sent as one ADF paragraph per line | Accepted |
| [0343](0343-a-jira-field-lookup-or-refusal-reaches-the-agent-as-a-fixed-message-naming-the-fields.md) | A Jira field lookup or refusal reaches the agent as a fixed message naming the fields | Accepted; relates to 0106 |
| [0344](0344-jira-custom-fields-takes-a-field-id-as-well-as-its-display-name.md) | Jira custom_fields takes a field id as well as its display name | Accepted |
| [0345](0345-jira-attachments-are-listed-by-the-attachment-field-and-downloaded-by-name.md) | Jira attachments are listed by the Attachment field and downloaded by name | Accepted; relates to 0092, 0341 |
| [0346](0346-the-n8n-node-gives-up-n8n-verification-to-keep-its-mcp-client.md) | The n8n node gives up n8n verification to keep its MCP client | Accepted; relates to 0289, 0292 |
