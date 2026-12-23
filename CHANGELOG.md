# Changelog

<!--
HOW TO USE THIS FILE

1. `## [Unreleased]` is permanent. A feature branch adds its user-visible change under that
   heading and nothing else. Do NOT open a concrete `## [X.Y.Z]` heading on a feature branch:
   two branches in flight would both claim the same next version, which is the exact failure
   docs/releasing.md records at commit d929510 ("Revert version bump -- will release together with other
   pending CRs") from the era when versions were hand-bumped in two files. Only the PR that cuts
   a release turns `## [Unreleased]` into `## [X.Y.Z] -- YYYY-MM-DD`, adds a fresh empty
   `## [Unreleased]` above it, and updates the two link definitions at the bottom. If a section for
   that version already exists (4.0.0's was opened early), MERGE `[Unreleased]`'s entries into it
   and fix its date -- renaming the heading would create a second one, and
   scripts/changelog_section.py refuses to render a version that has two.

2. This file is NEVER a version source. setuptools_scm derives the version from the git tag and
   remains the only one -- see docs/releasing.md. Nothing may parse this file to
   determine a version, and no version string lives in the source tree (`.tld/release-version` records the last stable version for `/tld:release` only; nothing builds from it). The dependency runs the
   other way: scripts/changelog_section.py reads a version *out* of this file to produce the
   GitHub Release body for that tag (see .github/workflows/build.yml).

3. Pre-release tags (`aN`/`bN`/`rcN`, and the older `-alphaN`/`-betaN` spellings) get no entry of
   their own. Their content is folded into the final version they led to, per Keep a Changelog.

4. A version that was tagged but never published (its release build failed before anything
   reached a GitHub Release or PyPI) gets no section of its own either. Fold its entries into the
   version that does ship, note the supersession at the top of that section, and point the shipped
   version's compare link at the last version that really shipped -- 4.1.5 does this for both 4.1.4
   and 4.1.3, chained: each failed tag folds into whichever section eventually ships, however many
   attempts that takes. The tag stays in git; the changelog describes what people can actually
   install.

5. Entries are ordered by version, NOT by date. The 3.4.x maintenance line and the 4.0 line ran
   in parallel, so 3.4.5-3.4.7 (2026-09-02/03) were cut after v4.0.0-alpha1..alpha4
   (2026-08-28/29). Sorting by date here would be actively misleading.
-->

All notable changes to PrivacyFence are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [8.4.0] - 2026-12-23

### Added

- **Jira attachments can be downloaded.** `jira_download_attachment` returns an issue's attachment inline when it is small and as a one-time link when it is larger, after your approval; `jira_get_issue` with `fields: ["Attachment"]` lists them. The Attachment field of `jira_get_issue`, `jira_search_issues_with_fields` and `jira_export_issues` now lists each attachment as id, name, type, size, created and author (#1241).

### Changed

- n8n node: the Operation list shows action labels (Call a tool, List tools).

## [8.3.3] - 2026-12-10

### Fixed

- **Jira Paragraph fields can be filled through `custom_fields`.** `jira_update_issue` sends a Paragraph (multi-line text) custom field as Jira's rich text, one paragraph per line, so fields such as User story or Acceptance Criteria no longer fail. `custom_fields` also takes a field's id from `jira_list_fields`, and when Jira refuses a field, or a field can't be found, the agent is told which one instead of "Tool call failed" (#1236).

## [8.3.2] - 2026-12-09

### Fixed

- The Salesforce connection check no longer calls `limits` when the user can't query the `Organization` object. `limits` also needs a permission some profiles lack, so those users were left with the connector disabled after sign-in. An `INVALID_TYPE` answer already proves the token works, so the check now passes and the org name shows as `unknown`.

## [8.3.1] - 2026-12-09

### Fixed

- A Salesforce user who can't query the `Organization` object (an `INVALID_TYPE` answer) no longer ends up with the Salesforce connector disabled right after a successful sign-in. The connection check now falls back to the `limits` call, which any API user can make.

## [8.3.0] - 2026-12-03

### Added

- **Reading a Peek page's HTML.** The new `peek_get_page_html` tool returns the HTML of a page by its slug, the latest version or one you name, after a review card. It works for pages the account only views, needs Peek 0.19.0 or later, and a **Peek — page** *Read* rule now covers it (rules saved earlier gain it through **Update rule**).

### Changed

- A scoped token's personal-data boxes now cover `confluence_download_attachment` like `drive_download_file`: the reads box for an attachment returned inside the result, the exports and downloads box for one delivered as a link ([#1215](https://github.com/privacyfence/privacyfence/issues/1215)). A Confluence download is now delivered the way its approval said: a link approval is no longer returned inline for a small file, and a reads-only token is refused rather than given a link when the attachment is too big for the result.

## [8.2.6] - 2026-11-27

### Fixed

- **Jira issues can be put under a parent.** `jira_create_issue` and `jira_update_issue` take `parent_key`, which sets the epic of a story or the parent of a subtask in every project type and shows the parent's key and summary on the approval card. `custom_fields` now refuses Parent, Epic Link and Parent Link and points to `parent_key`, and a failed create or update reports which Jira field failed and why instead of only "data was not an object" ([#1192](https://github.com/privacyfence/privacyfence/issues/1192)).

## [8.2.5] - 2026-11-27

### Fixed

- **Confluence search works again.** `confluence_search` and `confluence_cql_search` failed against the Atlassian gateway because the client called a CQL method that the Cloud library does not have; they now call the search endpoint directly ([#1189](https://github.com/privacyfence/privacyfence/issues/1189)).

## [8.2.4] - 2026-11-24

### Changed

- **Let reads return personal data covers more Drive reads.** A scoped token with the box now also lets covered Sheets value reads, earlier-version reads and Drive downloads returned inside the result carry personal data; the scan still runs and is audited. A download delivered as a link still needs the first box ([#1186](https://github.com/privacyfence/privacyfence/issues/1186)).

## [8.2.3] - 2026-11-23

### Fixed

- **An upgraded organization server is no longer refused as a desktop install.** A leftover `mcp_token` or `web_base_url` no longer stops PrivacyFence 8 when the 6.x `org/org_config.json` says `"mode": "org"`, also after `--retire-bundle` deleted the bundle ([ADR 0337](docs/adr/0337-an-organization-server-is-recognised-by-its-own-data.md), [#1182](https://github.com/privacyfence/privacyfence/issues/1182)).

## [8.2.2] - 2026-11-20

### Fixed

- **The n8n node's Arguments field can be set through the n8n MCP.** The node has a second version whose field is stored as `toolArguments`, because the n8n MCP rejects a parameter named `arguments`; existing nodes keep their field and keep working ([ADR 0336](docs/adr/0336-the-n8n-node-is-versioned-and-its-arguments-field-is-tool-arguments.md), [#1175](https://github.com/privacyfence/privacyfence/issues/1175)).

## [8.2.1] - 2026-11-20

### Fixed

- **A tool call that omits a required argument now fails with a clear error.** The reply names the missing argument and lists what the tool needs, instead of the connector's `missing 1 required positional argument` ([#1172](https://github.com/privacyfence/privacyfence/issues/1172)).

## [8.2.0] - 2026-11-20

### Added

- Administrators can set organization auto-accept rules on the Admin page; the audit log and its Excel export now say whether a person, their own rule, an organization rule or a scoped token's rule allowed each call (new Allowed By column).
- **A Drive rule that follows listings into subfolders.** The new scope "Google Drive — a folder and the subfolders reached by listing it" covers read and download of files in a folder and in the subfolders a `drive_list_folder` call returned under it, so a workflow can read a whole tree with one rule on the top folder. Add it in Settings or in a scoped token's rules ([ADR 0335](docs/adr/0335-a-drive-folder-tree-rule-follows-the-folders-a-listing-returned.md), [#1168](https://github.com/privacyfence/privacyfence/issues/1168)).

## [8.1.0] - 2026-11-19

### Added

- **Hosted MCP servers with their own sign-in.** It replaces the claim-based upstream servers of 8.0.0, which are removed (see Removed below). An operator can declare an upstream (`id`, `label`, `url`, optional `oauth` settings, for example Canva or Framer) and each person connects their own account on the Connect page. An administrator refreshes the server's tool list on the Admin page, reviews the defaults (read-only tools `review`, everything else `popup`) and saves; new or changed tools stay hidden until then. A tool set to `auto` keeps asking until a person makes an Always allow rule for it ([ADR 0329](docs/adr/0329-hosted-mcp-servers-sign-in-each-person-with-their-own-oauth-and-the-claim-feature-is-removed.md), [ADR 0331](docs/adr/0331-the-administrator-manages-each-upstream-servers-tools.md), [#1155](https://github.com/privacyfence/privacyfence/issues/1155)).

### Changed

- **The n8n node's npm package is now `@privacyfence/n8n-nodes-privacyfence`.** Install it in n8n under that name; the node's type is `@privacyfence/n8n-nodes-privacyfence.privacyFence`. It was never published under the old name `n8n-nodes-privacyfence` ([ADR 0328](docs/adr/0328-the-n8n-node-is-published-under-the-privacyfence-npm-scope.md)).

### Removed

- **Breaking: the claim-based upstream MCP feature of 8.0.0 is removed.** The identity claim and its signing keys, upstream audiences and group maps, the group-membership tool and its Admin page, the claim verifier and the reference server are gone, and a version 1 upstream file is refused at start. Anything that relied on them stops working after the upgrade, the `kh_*` tools included, and scoped-token approvals of upstream tools become void. Leftover files are never read or deleted: the server logs a warning for each one. A hosted MCP server that signs each person in with its own OAuth replaces the feature (issue #1155).

## [8.0.0] - 2026-11-18

### Added

- An upstream MCP server can now be the source of its own audiences: declare `audiences_tool` and PrivacyFence reads who holds each audience from that tool at startup and every five minutes (`audiences_refresh_seconds`), with no group map and no approvals for that upstream (#1153).
- **Auto-accept Drive files by tag.** The new rule scope "Google Drive — files with a tag" (set in Settings) covers read, download, update, restructure and delete on any file carrying the tag, at any folder depth, and never move, copy or upload. The new `drive_set_file_tags` and `drive_tag_folder_tree` tools tag one file or a whole folder tree after your approval, which no rule can replace. Anyone who can edit a file can change its tags, so a tag rule is only as trustworthy as the file's editors.
- **The Admin page shows the upstream MCP servers.** Admin → Upstream MCP servers lists each declared upstream with whether its tool list has arrived, its address, claim settings and callers, each declared tool with its gate and whether it is exposed, and the groups mapped to its audiences. It is read-only and never shows the declaration's path or text, or an address's path or query ([ADR 0319](docs/adr/0319-the-admin-page-shows-upstream-mcp-servers-read-only.md)).
- **PKCE can be turned off for one OIDC app.** `PRIVACYFENCE_OIDC_CLIENT_<NAME>_REQUIRE_PKCE=false` lets an app that cannot send PKCE, such as Forgejo, sign in through PrivacyFence's OIDC provider. It is on by default for every app, an app that sends PKCE anyway is still checked, and the daemon warns at start. See [Sign in to other apps](docs/oidc-provider.md) ([ADR 0318](docs/adr/0318-pkce-can-be-turned-off-for-one-named-oidc-app.md)).
- **Upstream MCP servers behind PrivacyFence.** An operator of an organization server can name another MCP server in a YAML or JSON file (`PRIVACYFENCE_UPSTREAM_MCP_FILE`) and declare which of its tools exist and how each is gated (reads run at once or are reviewed; every write asks for approval). AI clients see the tools as `<id>_<tool>`. Every call PrivacyFence forwards carries an EdDSA identity claim in the `X-PrivacyFence-Claim` header, bound to that one call, naming the person, their audiences and what is calling; the upstream verifies it with the single-file verifier in `contrib/verifier/pf_claim_verify.py` against the keys at `/upstream-mcp/jwks`, and filters its own queries by it. The contract is [docs/identity-claim.md](docs/identity-claim.md); the reference upstream is `scripts/upstream_mcp_reference_server.py`. See [Upstream MCP servers](docs/upstream-mcp.md) ([ADR 0297](docs/adr/0297-the-upstream-claim-is-an-eddsa-identity-claim-in-its-own-header-bound-to-one-call.md)).
- **Declare upstream MCP servers from a YAML file or inline in a Docker install.** The upstream declaration may be a YAML or JSON file, or the text of `PRIVACYFENCE_UPSTREAM_MCP` set in `compose.yaml`. A `grants` key in it is refused at start with "grants were replaced by groups": audiences come from `upstream_mcp.<id>.groups` in `admin_config.json`. A repeated key and a file over 256 KiB are refused. See Upstream MCP file (that section of the Docker guide has been removed) and [ADR 0288](docs/adr/0288-the-upstream-mcp-declaration-can-be-yaml-or-inline-and-seeds-the-grants.md).
- **Audiences come from Workspace groups.** `admin_config.json` maps each group to the audiences it holds on an upstream, and a scoped token can be limited to some of them when it is created, never more than its creator holds ([ADR 0298](docs/adr/0298-audiences-come-from-group-membership-and-tokens-only-narrow-them.md)).
- **A tool keeps group membership current, and an administrator approves additions.** An administrator creates a scoped token for `privacyfence_update_group_membership` and a job, such as an n8n workflow, sends it the Workspace group membership. Removals apply at once; additions to an audience other than `all` wait on **Admin → Group membership** until an administrator approves or declines them ([ADR 0299](docs/adr/0299-group-membership-is-updated-through-a-scoped-token-tool.md)).
- **The upstream claim key can be rotated.** `privacyfence-app --rotate-upstream-claim-key` publishes a new key and starts signing with it five minutes later, and `--revoke-upstream-claim-key KID` removes one at once. Every call forwarded to an upstream also writes one audit entry with the claim's `jti` and audiences.
- **An AI client can have a scoped token delivered into n8n.** On an organization server, an administrator sets `PRIVACYFENCE_N8N_URL` and `PRIVACYFENCE_N8N_API_KEY` and turns on Admin → Agent runtimes. `privacyfence_propose_scoped_token` then takes `deliver_to: {"runtime": "n8n"}`; once the person confirms, PrivacyFence creates the token as an n8n credential, and the new `privacyfence_runtime_credential_status` tool reports its id. Revoking or expiry deletes the credential within 5 minutes. Anyone who can edit workflows in that n8n can use and read the token ([ADR 0278](docs/adr/0278-a-scoped-token-can-be-delivered-into-an-agent-runtime-n8n-first.md)).
- **An n8n node for PrivacyFence.** `n8n-nodes-privacyfence` is a community node with a **List tools** and a **Call a tool** operation: pick one of the tools a PrivacyFence token allows, give a reason, and get the result as workflow data, without setting up an MCP Client node by hand. It is published to npm with provenance on stable releases and is MIT-licensed; see [docs/n8n-node.md](docs/n8n-node.md).
- **An administrator can let a scoped token call a gated upstream tool.** In Settings → Scoped tokens → New token, an administrator can tick an upstream `popup` or `review` tool under "Upstream tools that change data or release results unseen", so an unattended n8n workflow can call it with no card. The tick is a rule inside the token, tied to the operator's declaration of the tool: if the declaration changes, the call is refused before it reaches the upstream. A `review` result still cannot carry personal data, and an AI client cannot propose such a token. See [Letting a token call a gated upstream tool](docs/upstream-mcp.md) and [ADR 0300](docs/adr/0300-an-administrators-tick-approves-a-gated-upstream-tool-for-a-scoped-token.md).
- **An upstream can opt in to the person's email as a visibility input.** An operator adds `email_for_visibility: true` to an upstream in the upstream MCP file (it needs `identity_claim: required`); the identity claim then carries the person's verified, lower-cased email (ASCII addresses only; scoped tokens and services never carry one) so the upstream can decide what a query returns. Without the key `email` stays audit-only and the claim is unchanged. See [Email as a visibility input](docs/identity-claim.md) and [ADR 0310](docs/adr/0310-email-is-an-opt-in-visibility-input-of-the-identity-claim.md).
- **Create a new Apps Script project.** The new `apps_script_create_project` tool creates an empty standalone Google Apps Script project without an approval card, so an AI client can start a new script without you making one in script.google.com first. Writing its code still needs your approval, PrivacyFence still never runs a script, and no new Google permission is asked for ([ADR 0324](docs/adr/0324-apps-script-can-create-an-empty-project-without-a-card.md)).

### Changed

- **A release builds the organization image, privacyfence-sync and the SBOM only.** It no longer builds or attaches the macOS, Windows or Linux installers or the Claude extension; the release archive keeps its uploads and writes no manifest or `latest` pointer ([ADR 0306](docs/adr/0306-releases-build-the-org-image-privacyfence-sync-and-the-sbom-only.md)).
- **The `privacyfence` package is no longer published on PyPI and is not installed with pip.** The Docker image is the only install; 7.x releases stay on PyPI, its wheel is built only inside the image build, and `privacyfence-sync` is unchanged ([ADR 0309](docs/adr/0309-the-organization-image-is-the-only-distribution.md)).
- **A configuration with `mode: local` refuses to start; no mode means organization mode.** `PRIVACYFENCE_MODE=local` or `"mode": "local"` in `org_bundle.json` stops the start with a message that points to [Moving to organization mode](docs/moving-to-organization-mode.md); any other value but `org` is refused too ([ADR 0303](docs/adr/0303-the-mode-setting-accepts-only-org.md)).
- **The AI agent pages describe the custom-connector and Docker path.** The Claude Desktop, Claude Code, ChatGPT and overview pages no longer describe the extension, desktop mode or the companion app; they connect to the Docker image or an organization server and link the install page.
- **The website describes PrivacyFence as the Docker image or an organization server.** The enterprise, FAQ, security, privacy, GDPR, how-it-works and Telegram pages and the architecture diagram no longer describe the desktop installers, the extension or the companion app, and the install page names the Docker guide for a reverse proxy.
- **8.x refuses a data directory that is not ready for it.** On start, PrivacyFence checks the data directory before it loads any configuration and leaves a refused directory untouched. One that belongs to a desktop install is refused with "This data directory (…) belongs to a PrivacyFence desktop install."; one that a 7.x release has not yet marked "Ready for PrivacyFence 8: yes" is refused with "This data directory (…) has not been prepared for PrivacyFence 8." Each message says what to do next. A fresh directory is marked at first start, including one whose only content is an `org/admin_config.json` written before that start. See [Moving to organization mode](docs/moving-to-organization-mode.md) ([ADR 0302](docs/adr/0302-8x-refuses-a-data-directory-that-is-not-ready-for-it.md), [ADR 0317](docs/adr/0317-an-org-directory-holding-only-admin-config-is-fresh.md)).
- **PrivacyFence needs Python 3.11.5 or newer** (it was 3.11). The fixed releases of `soupsieve`, which `beautifulsoup4` depends on, do not install on 3.11.0 to 3.11.4. The Docker image is not affected.
- **A token delivered to n8n keeps its credential when it expires, and a person can extend the token.** Settings → Scoped tokens has an **Extend** button on every token: it sets the token to expire the chosen number of days from today, behind the same confirmation and passkey step-up as creating a token. An expired token's n8n credential is no longer deleted; it is deleted when the token is revoked, and works again when the token is extended. `privacyfence_runtime_credential_status` answers `expired` for such a token ([ADR 0283](docs/adr/0283-only-a-person-can-extend-a-scoped-token-from-today-capped-by-max-days.md), [ADR 0284](docs/adr/0284-an-expired-tokens-n8n-credential-is-kept-until-the-token-is-revoked.md)).
- **Admin → Agent runtimes has a credential type for n8n.** The default is unchanged: delivery still creates an n8n bearer credential for the MCP Client node. Choosing **PrivacyFence node** makes delivery create a `privacyFenceApi` credential that holds the token and this server's address, for the PrivacyFence node; delivery then refuses, before a token is created, when the community node is not installed in that n8n. Tokens already delivered keep their type. See [docs/n8n-node.md](docs/n8n-node.md).
- **n8n delivery can be switched on from the server environment.** An operator of an organization server sets `PRIVACYFENCE_N8N_DELIVERY=true` in `privacyfence.env` to turn on n8n delivery, scoped tokens and AI token proposals without opening Admin, and `PRIVACYFENCE_N8N_PROJECT_ID` and `PRIVACYFENCE_N8N_MCP_URL` fill the n8n project and PrivacyFence address. A variable that is set locks its field on Admin; `true` without the n8n address and key refuses the start ([ADR 0294](docs/adr/0294-n8n-delivery-can-be-switched-on-from-the-server-environment.md)).
- **Breaking: `privacyfence_status` no longer returns `deprecation` or `next_step: "open_privacyfence_companion"`, and the server instructions no longer mention the companion app.** A client that reads either field must stop; an install that is not set up now answers `next_step: "contact_your_administrator"`, and the server instructions tell the model to send the person to the PrivacyFence server's Connect page or their administrator ([ADR 0301](docs/adr/0301-desktop-mode-and-its-installers-are-removed-in-8.md)).
- **Breaking: the server no longer reads or writes a path on a computer.** A tool given a path instead of an `upload:<id>` reference from `privacyfence_create_upload_slot` answers with the instruction to use an upload slot, and a download comes back as a one-time link. An argument a tool does not declare is ignored instead of raising an error, so an agent holding an older tool schema keeps working ([ADR 0304](docs/adr/0304-files-move-by-upload-slot-inline-bytes-or-one-time-link-only.md)).

### Removed

- **The OIDC provider no longer sends a `groups` claim.** `PRIVACYFENCE_OIDC_CLIENT_<NAME>_GROUPS` and `…_GROUPS_ALLOWED` from the 8.0.0 pre-releases are gone, and discovery no longer lists the `groups` scope or claim. A server that still sets either refuses to start: turn off the app's group-to-team mapping first, then remove them ([ADR 0323](docs/adr/0323-the-oidc-provider-sends-no-group-membership.md)).
- **`destination_dir` and `local_path` on the Drive and Gmail tools.** `drive_download_file` and `gmail_download_attachment` no longer take `destination_dir`; a small file comes back inline and a larger one as a one-time link. `drive_upload_file` no longer takes `local_path` (give `upload_id` or `content_base64`), and the Gmail `*_with_attachments` tools take `upload:<id>` references only ([ADR 0304](docs/adr/0304-files-move-by-upload-slot-inline-bytes-or-one-time-link-only.md)).
- **`destination_dir` on the Salesforce, Jira and Assets export tools.** `salesforce_export_report`, `jira_export_issues` and `assets_export_objects` no longer take `destination_dir`; the file comes back as a one-time download link ([ADR 0304](docs/adr/0304-files-move-by-upload-slot-inline-bytes-or-one-time-link-only.md)).
- **`destination_dir` and `local_path` on the Grist, Peek and Confluence tools.** `grist_export_records` and `grist_export_sql` no longer take `destination_dir` (the file comes back as a one-time download link), `confluence_download_attachment` no longer takes it (a small attachment comes back inline, a larger one as a link), and `grist_import_csv`, `grist_update_csv` and `peek_upload_page` no longer take `local_path` (give `upload_id`; `peek_upload_page` also takes `html`) ([ADR 0304](docs/adr/0304-files-move-by-upload-slot-inline-bytes-or-one-time-link-only.md)).
- **The file bridge.** The `X-PrivacyFence-File-Bridge` header, the `need_uploads` and `deliver` handshake in the result's `_meta`, and the bearer-authenticated `/mcp-files/uploads` and `/mcp-files/downloads` routes are gone; the capability routes `/mcp-files/slots/{slot}` and `/mcp-files/fetch/{token}` stay ([ADR 0304](docs/adr/0304-files-move-by-upload-slot-inline-bytes-or-one-time-link-only.md)).
- **The download page, the releases page and the download counter.** `/download/` is now a short page that links to [the install page](https://privacyfence.eu/install/) and to GitHub Releases, where the installers of PrivacyFence 7 remain; `/releases/` and the download count on the home page are gone, and the site no longer contacts `downloads.privacyfence.eu`, and the Worker behind it and its deploy workflow are deleted ([ADR 0305](docs/adr/0305-the-download-page-and-worker-are-retired.md)).
- **The desktop command-line flags.** `privacyfence-app` no longer takes `--windows-service`, `--print-sign-in-link`, `--print-mcp-token`, `--peek-login`, `--telegram-setup` or the `--<connector>-oauth` sign-in flags; sign in to connectors on the Connect page (/connect).
- **Privilege separation and its installer scripts.** The Linux, macOS and Windows privilege-separation scripts and the Windows ACL audit are gone; an install keeps its data in the one data directory.
- **The desktop installers, the `.mcpb` extension and the packaging files.** The macOS DMG and `.pkg`, the Windows installer, the Linux `.deb`, the Claude Desktop `.mcpb` extension and the build files behind them are removed; the Docker image is the way to run PrivacyFence.
- **The companion app.** `privacyfence-companion` and the macOS, Windows and Linux installers that carried it are gone, with the menu-bar and tray items, the control channel and the sign-in links it minted; people sign in to an organization server or the Docker image in the browser ([ADR 0301](docs/adr/0301-desktop-mode-and-its-installers-are-removed-in-8.md)).
- **The Claude Desktop extension and its registry entry are no longer published.** No `.mcpb` is built or attached to a release, and nothing updates the MCP registry listing; the entry already published is left as it is, and its workflow is removed ([ADR 0308](docs/adr/0308-the-mcp-registry-listing-of-the-extension-is-no-longer-published.md)). Connect Claude Desktop to the server as a custom connector.

### Fixed

- **Jira Assets errors say what Atlassian answered.** A failed Assets call now reports the HTTP status and Atlassian's own reason instead of "400 Client Error: Bad Request for url …", and the message no longer contains the site's cloud id or Assets workspace id. The message also names the failing route and shows the reply text when Atlassian sends no standard reason.

## [7.0.2] — 2026-11-06

### Fixed

- **One person's unattended session no longer makes everyone else's calls unattended.** On an organization server, a client that sends no MCP session id (claude.ai does not) shared one fallback session with every other such client, so a scheduled run that called `privacyfence_begin_unattended_session` made every other person's gated calls fail with "this connection is in an unattended session" until someone's Claude called `privacyfence_end_unattended_session`. The unattended flag now belongs to one person's one session, and a connection without a session id (a client on the session-less MCP protocol, such as claude.ai) is refused with an error that points to scoped tokens instead of being marked unattended (its gated calls ask for approval as usual). The start, end and denial lines in the daemon log now name the person and a short session reference, and the audit log's start and end entries carry the same reference.

### Changed

- **privacyfence-sync docs agree with the code.** The recipe guide no longer says that names, email addresses and phone numbers trip the PII check (currency amounts and IPv4 addresses do, and both can be turned off), no longer says that a scoped-token run needs the Unattended sessions switch, and lists `drive_get_file_content` among the reads that **Let reads return personal data** covers ([#1073](https://github.com/privacyfence/privacyfence/issues/1073)).

- **Docs: a Claude Code cloud routine with a scoped token.** [Connect Claude Code](https://privacyfence.eu/docs/connect-claude-code/#a-cloud-routine-with-a-scoped-token) explains how to run a scheduled cloud routine under a scoped token's rules and personal-data settings instead of your own sign-in. The routine gets a cloud environment of its own, with the token saved as a network secret for the deployment's host and PrivacyFence added as an HTTP MCP server.

## [7.0.1] — 2026-11-01

### Added

- **An Install page on privacyfence.eu.** [privacyfence.eu/install](https://privacyfence.eu/install/) asks who uses PrivacyFence, whether it comes with the built-in presentation tool (Peek) and data lake (Grist), how people sign in, which apps connect the services and what sits in front, and gives the commands for that setup. **Install** replaces Download in the site's header ([ADR 0277](docs/adr/0277-the-websites-primary-call-to-action-is-install.md)).

### Changed

- **privacyfence.eu describes PrivacyFence 7.** The homepage, Enterprise, How it works, FAQ, Security, GDPR, comparison, AI agent and connector pages describe the built-in sign-in apps (and an organization's own), the Admin page, the organization server started from environment variables in Docker, single-user Docker and its limits, and desktop mode's deprecation. The [download page](https://privacyfence.eu/download/) recommends single-user Docker for one person and keeps the desktop installers as deprecated.
- **Docs for single-user Docker.** The organization guide sends a single person to the Docker image instead of the deprecated desktop install, How it works describes single-user mode and `PRIVACYFENCE_MODE`, and [Connect Claude Code](https://privacyfence.eu/docs/connect-claude-code/) and [Connect Claude Desktop](https://privacyfence.eu/docs/connect-claude-desktop/) have a Single-user Docker section.
- **The OAuth relay documentation is on privacyfence.eu.** `docs/oauth-relay.md` is published at [privacyfence.eu/docs/oauth-relay](https://privacyfence.eu/docs/oauth-relay/) from the next release, and the relay terms and privacy statement link it; until then the link opens the file on GitHub ([ADR 0276](docs/adr/0276-links-to-a-docs-page-the-next-release-publishes-fall-back-to-github.md)).

## [7.0.0] — 2026-11-01

**Breaking changes; this release is 7.0.0.** The entries marked *Breaking* below are the ones that need action before or after the upgrade: allowed domains trust only verified email addresses; organization servers read no bundle for their apps and settings; the 6.x `org_config.json` is read as `org_bundle.json`; and `build_org_bundle.py` refuses the options that moved. Every start of 7.x upgrades all stored data, so upgrade to 8 only from 7.x.

### Added

- **Peek and Grist on a single-user install.** With the same variables and Peek and Grist on `localhost`, a single-user install connects them for its one person, `admin@privacyfence.localhost`, at start and at each sign-in.
- **Automatic accounts from the environment.** `PRIVACYFENCE_PEEK_AUTO_PROVISION=true` and `PRIVACYFENCE_GRIST_AUTO_PROVISION=true` offer Peek or Grist and turn their automatic accounts on, shown as set by the server on Admin → Services.
- **Sign in to other apps with PrivacyFence.** `PRIVACYFENCE_OIDC_CLIENTS` names web apps, such as Peek and Grist, that sign people in through PrivacyFence (OpenID Connect at `<server>/oidc`), with the same identity PrivacyFence has. Each app needs `PRIVACYFENCE_OIDC_CLIENT_<NAME>_REDIRECT_URIS` and a `_SECRET` or `_SECRET_FILE` of at least 32 characters; PKCE is required, and ID tokens are signed with an RS256 key generated once in the organization directory as `oidc_signing_key.pem` (delete it to rotate). A local-mode install that sets the variable refuses to start.
- **Built-in OAuth apps for organization servers and the Docker image.** Google, Slack, Salesforce, Atlassian and Miro have PrivacyFence apps built into the organization image and the PyPI package, so a fresh server connects them with no app registration and no bundle; Telegram needs none. A provider with a signed connector config uses that instead. The desktop installers carry no built-in apps, and desktop mode keeps using the bundle. Sign-in goes through the PrivacyFence relay (below). Until Google verifies the built-in Google app, people see Google's unverified-app screen and the app is capped at 100 users across every install; an organization that needs neither registers its own Google app. Each Salesforce org's administrator installs the PrivacyFence package once, and Slack's built-in app reads in limited mode (below). The provider setup guides are now for an organization's own app only, and say not to mark the built-in app as trusted or pre-approved ([ADR 0255](docs/adr/0255-built-in-oauth-apps-ship-in-every-distribution.md)).
- **The OAuth redirect relay, `oauth.privacyfence.eu`.** A Cloudflare Worker (`cloudflare/oauth-relay/`, deployed from `main` on its own track, never by a release tag) forwards a provider's redirect to the organization server that sent the sign-in. It forwards only to a host that proved it controls its name by serving the hash of a secret at `/.well-known/privacyfence-relay` and sending the relay the secret, so only that server can register its host or change its registration; it refuses hosts under a private public-suffix such as `github.io`, forwards a localhost server's redirect straight to the person's own browser, keeps no logs, stores no authorization code and holds no token or client secret. Every new registration, and every sign-in domain a host newly proves, emails the maintainers (at most three mails a day per host, none for a removed or re-added domain), a reported host is revoked within one working day, and registrations are rate-limited (an IPv6 client by its /64) and accept only a JSON body. Its terms are at <https://privacyfence.eu/relay-terms/> and the maintainer runbook is `docs/oauth-relay.md` ([ADR 0259](docs/adr/0259-org-servers-use-built-in-apps-through-a-domain-verified-relay.md)).

- **Tools to sign a connector config.** An organization's own app for Google, Slack, Salesforce, Atlassian, Miro or Grist is a signed text file, and now an administrator can make one without writing code. `scripts/sign_connector_config.py keygen` writes a private signing key and shows its fingerprint, and `sign` signs one provider's client ID and secret; the secret is read from `--client-secret-file` or a hidden prompt and `--client-secret` on the command line is refused, so it never reaches `ps` or the shell history. Output files are created with mode 0600 and never overwrite an existing file. The same job runs in a browser page that sends nothing anywhere (no network access, no outside resource, no form; its Content-Security-Policy pins its own script and style by hash); both produce byte-identical files for the same input, and a release carries the script and the page (`privacyfence-connector-config-tool.html`) for offline use.
- **An Admin API for organization servers.** Administrators can change which services the server offers, the Peek and Grist addresses, Jira Assets, unattended sessions, file delivery, web push, sign-in restrictions, step-up, scoped tokens and audit forwarding through `POST /api/admin/<action>`, and read the result from `GET /api/admin/state`. Every sensitive change asks for a passkey even when step-up is off, and a change is recorded in the audit log under the administrator. Changes to which services are offered take effect at once; the rest are saved and listed as waiting for a restart. The Admin page that uses it comes later.
- **The Admin API on a desktop install, and room-directory and bundle uploads through it.** The owner can make the same changes (services, Peek and Grist addresses, Jira Assets, unattended sessions, clearing rooms) with `POST /api/admin/<action>`, upload a room directory file written by `sync_room_directory.py` to `POST /api/admin/rooms/upload`, and install an organization config bundle at `POST /api/admin/org_config/upload`. Each of these asks for a passkey even when step-up is off, and the desktop state reports a bundle that carries settings the admin configuration now owns.
- **An Admin page, with a Services section.** `/admin` is a new item in the navigation: on a desktop install for the owner, on an organization server for administrators (anyone else sees "Only administrators can open this page."). It lists every service with a switch to offer or stop offering it, which app it uses (your organization's own, or the built-in PrivacyFence app through `oauth.privacyfence.eu`), a link to the provider's setup guide and a reminder that changing the app makes everyone connect again. Slack and Miro rows that use the relay say their sign-in codes pass through it without PKCE. Peek and Grist rows show their server address (or a form for it, unless the server's operator fixed it), and on an organization server the automatic-accounts switch and trust checkbox, or the reason they are unavailable. An organization server also shows whether it is registered with the relay, with a link to the relay terms. Desktop installs get the configuration-file upload here.
- **The Admin page's Features and Organization configuration sections.** Features holds Jira Assets (a switch and an optional workspace id), the Grist and Peek server addresses (hidden when the server's operator fixed them), the unattended-sessions switch and the room directory (how many rooms, when they were synced, an upload and a clear button). Organization configuration, which installs the configuration file on a desktop install, moves here from Settings with a clearer description, and `POST /api/settings/org_config/upload` is gone; use `POST /api/admin/org_config/upload`.
- **The Admin page's organization sections.** On an organization server, administrators get File delivery, Sign-in, Step-up, Scoped tokens, Audit forwarding, Privacy Filter (with the PII Detection Gate) and Stats, each a form that saves its whole section with a passkey. A fresh server shows the values in force. Step-up only offers stricter choices ("Relaxing step-up is a file edit (ADR 0068)."), Scoped tokens has the checkbox that lets AI clients propose a token, and Audit forwarding shows the bearer-token variable's name read-only. Features gains the web push switch. After a change that needs a restart, a banner lists what to restart.
- **Upload and remove an organization's own apps on Admin → Services.** On an organization server each provider row (Google, Slack, Salesforce, Atlassian, Miro, Grist) gets "Upload a connector config…" and, once one is stored, "Remove our own app". The row says which app is in use: your organization's own (its client ID, the file's serial, the date it was signed and the signing key's fingerprint), or the built-in one. The first upload asks you to check the signing key's fingerprint before the server trusts it; every later file must be signed with the same key and carry a higher serial. Both actions ask for a passkey even when step-up is off, are recorded in the audit log without the secret, and take effect at once; removing an app makes everyone who connected that service connect again. The page links to the browser signing tool and to the Python tool, and shows the legacy-bundle notice while an upgraded server still has one.
- **Salesforce: an install link for each org, and a login URL on Admin → Services.** The built-in Salesforce app ships as a package that each customer org installs once. When the build carries the package's install link, the Salesforce row shows it with a copy button, so you can send it to that org's Salesforce administrator, and a Connect attempt that Salesforce refuses because the app is not installed says "Your Salesforce administrator has to install PrivacyFence in your org first." An org that blocks `login.salesforce.com` can set its My Domain URL in the new **Login URL** field (also reachable as `POST /api/admin/set_salesforce_login_url`); only `login.salesforce.com`, `test.salesforce.com` and Salesforce's own `my.salesforce.com` origins over https are accepted, because that host receives the sign-in. A connector config's own `login_url` still wins. Changing it asks for a passkey and takes effect at once.
- **Slack with the built-in app reads channel history through search, and the Admin page offers your workspace's own Slack app.** Slack limits apps outside its Marketplace to one history or thread request a minute and 15 messages a call. Until PrivacyFence is listed, `slack_get_channel_history` reads through Slack search (some message subtypes are missing, a just-posted message can lag, and thread replies come back as top-level matches) and says so in the result and the tool description; it falls back to the history call, and says why, for a conversation search cannot be scoped to. `slack_get_thread_replies` reads at most 15 replies and names the limit, and the approval card for a threaded reply no longer waits on a lookup of the thread's first message. The built-in Slack row on Admin → Services explains the limit and has a **Create your workspace's own Slack app** button that opens Slack's create page with a ready manifest for this server; sign the app's Client ID and Secret as a connector config and upload it on the same row to read at full speed. An internal Slack app serves one workspace, and switching makes everyone connect again.
- **The mode and the server address can come from the environment, and organization mode runs single-user on localhost.** `PRIVACYFENCE_MODE` (`local` or `org`) sets the mode when `org_bundle.json` has none (a bundle and the variable that disagree refuse the start), and `PRIVACYFENCE_BIND_HOST`, `PRIVACYFENCE_PORT`, `PRIVACYFENCE_ISSUER_URL` and `PRIVACYFENCE_TRUSTED_PROXIES` (comma-separated) fill the `server` values a bundle leaves out. Organization mode without an `idp` section is now single-user mode: one administrator, served only at `http://localhost` or `http://127.0.0.1`, and refused on a data directory that belonged to an organization server. The Docker image sets `PRIVACYFENCE_MODE=org` and `PRIVACYFENCE_BIND_HOST=0.0.0.0`, so it starts without a bundle in single-user mode (its health check follows `PRIVACYFENCE_PORT`).
- **An organization server can take its identity provider from environment variables, with no bundle.** `PRIVACYFENCE_IDP_ISSUER` and `PRIVACYFENCE_IDP_CLIENT_ID` (both or neither) start a multi-user server; the client secret comes from `PRIVACYFENCE_IDP_CLIENT_SECRET` or, better, from the file named by `PRIVACYFENCE_IDP_CLIENT_SECRET_FILE` (a Docker secret), never both. `PRIVACYFENCE_IDP_ADMIN_GROUP_CLAIM`, `PRIVACYFENCE_IDP_ADMIN_GROUP_VALUES`, `PRIVACYFENCE_IDP_STEP_UP_ACR_VALUES` (comma-separated), `PRIVACYFENCE_IDP_TRUST_UNVERIFIED_EMAIL` (`true` or `false`) and `PRIVACYFENCE_ADMIN_EMAILS` fill the rest. A bundle that has an `idp` section still wins and the start logs that the variables are ignored; a legacy organization bundle with no `idp` section is refused until the variables are set. The first start with an identity provider records `org_server` in `org/admin_config.json`, so removing the variables later is refused as a single-user start instead of exposing the server. The Docker image's entrypoint says when it uses the environment, and `deploy/docker/privacyfence.env.example` and a commented Docker secret in `compose.yaml` show the setup. The client secret never appears in a log line, a repr or an error message.
- **Signing in to a single-user install: a setup code, then a passkey.** At its first start a single-user server logs `Setup code: XXXX-XXXX. Open http://localhost:<port>/login to set up your passkey.` Entering that code at `/login` (case and the dash do not matter) signs you in as the one administrator and takes you to Passkeys to add a passkey; every later sign-in uses the passkey. The code works once, is used up by five wrong attempts, and stops working for good once a passkey exists; restarting with no passkey enrolled logs a new one. AI clients connecting over MCP sign in the same way: `/authorize` sends the browser to `/login`, and after the passkey is added a **Continue** link on Passkeys takes the authorization on to its consent page, exactly as on a server with an identity provider. Step-up and approvals use the same passkey. Sign-ins and refusals are recorded in the administrator's audit log, never with the typed code. Session cookies are not marked `Secure` on plain `http://localhost`, where Safari would drop them.
- **Every start now brings everyone's data up to date and records it in `data_format.json`.** At each start PrivacyFence finishes the older-format upgrades for every person who has data on the server, whether or not they have signed in since: leftover version-1 policy sections, version-2 auto-accept rules, scoped tokens that only name rules, and the retired verb names (`create`, `draft`, `copy`, `share` and the others), which are rewritten to their current names in `settings.yaml` and in each token's own rules. Only the `verbs` of a rule are changed, and the previous file is kept beside it (`settings.yaml.pre-canonical-verbs.bak`, `scoped_tokens.json.pre-canonical-verbs.bak`, readable by you only). When nothing is left over and the admin configuration exists, the data directory gets a `data_format.json` marker; anything that stops it is logged at the start as `Not ready for PrivacyFence 8: ...` and the next start tries again. A data directory marked by a newer release is refused with a message naming the release to install. PrivacyFence 8 will require the marker, so upgrade to 8 only from 7.x: start 7.x once and check the Admin page says `Ready for PrivacyFence 8: yes.`
- **The Admin page says whether the install is ready for PrivacyFence 8.** At the bottom of every section it shows `Ready for PrivacyFence 8: yes.`, or `Ready for PrivacyFence 8: not yet.` with the number of problems found at the last start, the first three of them, and a reminder to fix them and restart.
- **The Peek and Grist provisioning keys can come from a file.** `PRIVACYFENCE_PEEK_PROVISIONING_KEY_FILE` and `PRIVACYFENCE_GRIST_PROVISIONING_KEY_FILE` (or the `_FILE` form of a custom key variable) name a file holding the key, such as a Docker secret, instead of putting it in the environment; setting both the plain variable and the file refuses the start, and so does a file that cannot be read. `--peek-release` and `--grist-release` read the key the same way. The Admin page's "key set" state follows either form, and `deploy/docker/privacyfence.env.example` and `compose.yaml` show the Peek and Grist variables. The key never appears in a log line, a row or an error message.
- **Administrators can be named by email, and email-based sign-in rules now need a verified address.** `PRIVACYFENCE_ADMIN_EMAILS` (comma-separated) makes the people who sign in with those addresses administrators, but only when the identity provider says the address is verified (`email_verified` is exactly `true`), and for Google only when the account's Workspace domain (`hd`) matches the address. Matching ignores case and surrounding spaces; an address with a non-ASCII character never matches. Identity providers that do not send `email_verified`, such as Microsoft Entra ID, name administrators with the group claim instead.
- **Breaking: an organization server's own OAuth apps are signed connector configs, not a bundle.** On an organization server each provider's own app (Google, Slack, Salesforce, Atlassian, Miro, Grist) is a small signed text file stored unchanged in `org/connector_configs/<provider>.txt` and verified again at every start; a file that no longer verifies refuses the start and names the provider. The first signing key is pinned only when its fingerprint was confirmed, a different key is refused, and each provider's serial must be higher than any accepted before, also after the config is removed. Without a connector config a provider uses the built-in app, or none. The tools that sign these files and the Admin page that takes them come later.
- **An upgraded organization server keeps its apps and moves its settings to the environment.** The first start with a bundle adopted from 6.x imports its app credentials once as connector configs (the bundle's own signing key becomes the pinned key) and then ignores the bundle's credential sections. The bundle is still read for `mode`, `server` and `idp`, and every start logs a warning saying so. `privacyfence-app --print-env-from-bundle` prints the matching `PRIVACYFENCE_*` lines without the identity provider's client secret (`--idp-secret-file PATH` writes it to a new file readable only by you), and `privacyfence-app --retire-bundle` imports the credentials if that has not happened, records the retirement and deletes `org/org_bundle.json` once the environment says the same mode, server address and identity provider. An organization server refuses a bundle that differs from the one it adopted.
- **Built-in Google sign-in for organization servers (opt-in).** `PRIVACYFENCE_IDP=builtin-google` signs people in with PrivacyFence's own Google app instead of one you register; it needs `PRIVACYFENCE_ADMIN_EMAILS`, a public `https://` server address and a build that carries the built-in app, and cannot be combined with any `PRIVACYFENCE_IDP_*` variable (a legacy bundle's `idp` section still wins over it). Because any Google account can finish Google's side, the server refuses everyone by default: only the listed administrators and people in the allowed domains may sign in, each with a verified address whose Google Workspace domain (`hd`) matches it. Personal Google accounts have no `hd` and cannot sign in this way, and `PRIVACYFENCE_IDP_TRUST_UNVERIFIED_EMAIL` cannot be used with it. `PRIVACYFENCE_ALLOWED_DOMAINS` (comma-separated domain names) seeds the allowed domains on the first start only; afterwards they are edited on Admin → Sign-in, which also names the built-in sign-in and lists the administrators read-only. Any other `PRIVACYFENCE_IDP` value refuses the start. `deploy/docker/privacyfence.env.example` shows the setup.
- **The built-in Google sign-in goes through the PrivacyFence relay, and each sign-in domain is proven in DNS.** Browser sign-in, an AI client's sign-in and the sign-in again for an approval all redirect through `oauth.privacyfence.eu`; a server using its own identity provider keeps its redirect addresses unchanged. Because every server shares PrivacyFence's Google app, each sign-in finishes only with its own one-time state, PKCE verifier and ID-token nonce. The server registers with the relay from its first start and sends the Google Workspace domains of its administrators and allowed domains; nobody from a domain can sign in until it has a DNS TXT record `_privacyfence-relay.<domain>` with the value the server gives, `pf-relay=v1:` and a SHA-256 that covers the server's own host name, so the record works for that server only. A verified domain is dropped only when its record is removed. A public suffix such as `co.uk` in the allowed domains is refused on its own and reported in the log; the other domains and the built-in connectors are unaffected. The server logs the record to add for each missing domain at every start and after each registration, and `privacyfence-app --relay-dns-records` prints the same lines and exits. A domain is checked again within the hour. Until the relay registration succeeds `/login` says `Sign-in is starting up`, and while no domain is proven it says `Sign-in is waiting for DNS`, instead of sending anyone to Google. If `relay_token.txt` is lost and replaced, or the server moves to another address, every record must be published again with the new value the log gives.
- **The Admin page names the server's own Peek and Grist key variable.** When automatic accounts are on but the provisioning key is missing, the Services line names the variable the server actually reads, not always the default name.

### Deprecated

- **Deprecated: desktop (local) mode, to be removed in PrivacyFence 8.** The daemon logs a warning at every start, `privacyfence_status` carries a `deprecation` notice for the AI client to relay once (`null` in organization mode), every desktop page shows a strip with the same text, and the companion shows a one-time desktop notification. PrivacyFence's built-in sign-in for Google, Slack, Salesforce, Atlassian and Miro works only in organization mode and the Docker image; move to an organization server, or try the Docker image on your computer. `docs/moving-to-organization-mode.md` explains the two ways forward ([ADR 0261](docs/adr/0261-local-mode-is-deprecated-in-7-and-removed-in-8.md)).

### Changed

- **The single-user administrator is `admin@privacyfence.localhost`** (it was `admin@localhost` in 7.0.0a1), because Grist refuses an address whose domain has no dot. Passkeys keep working. A local stack built from `main` that already connected Peek or Grist needs `privacyfence-app --peek-release single-user` and `--grist-release single-user` once.
- **The Docker deploy files set the server's domain once, and the Quick start walks through a fresh server.** `deploy/docker/compose.yaml` now sets `PRIVACYFENCE_ISSUER_URL` to `https://<PF_HOSTNAME>` from `.env`, and `PRIVACYFENCE_TRUSTED_PROXIES` to Caddy's address, so `privacyfence.env` no longer repeats the domain; these win over the same names in `privacyfence.env`, so an existing file with them keeps working and the lines are simply unused. A new `deploy/docker/env.example` is the template for `.env`. `docs/org-mode-docker.md`'s Quick start now creates the deploy folder (owner, modes, `sudo`), fetches all four files, says which ports are actually needed (TCP 443; TCP 80 recommended; UDP 443 optional), that a Cloudflare-proxied record must be set to DNS only, that a pre-release needs its exact image tag, and what the relay's `proof_failed` and `too_soon` mean.
- **Startup warnings and the bundle script point to the current settings.** The warnings about a changed `org_config.json` or settings the bundle still carries, the mode-mismatch error, `build_org_bundle.py`'s closing note and the "no Google organization config" errors now name the environment file, the Admin page and signed connector configs, and **Admin → Organization configuration → Install configuration file…**, instead of the removed "Install/Update Organization Config…" and "rebuild the bundle".
- **Breaking: allowed domains (Admin → Sign-in) now trust an address only when the identity provider reports it verified.** A sign-in whose `email_verified` is missing or not `true` is refused, and with Google the account must also carry the matching `hd`. The value must be the boolean `true`: Amazon Cognito sends the string `"true"` and is refused like Entra. With Google, a Workspace user on a secondary domain is always refused, because `hd` must equal the address's domain. Organizations on Microsoft Entra ID, which never sends `email_verified`, set `PRIVACYFENCE_IDP_TRUST_UNVERIFIED_EMAIL=true` (or `idp.trust_unverified_email` in an upgraded server's legacy bundle) to keep their allowed domains working; Google's `hd` rule still applies, and administrators named by email never use it.
- **Identity-provider subjects that look like a reserved folder name are hashed.** A `sub` of `local` or `single-user`, or one starting with `os-`, becomes `idp-` plus a hash, so nobody signing in through the identity provider can land in a single-user or per-OS-user data folder. Adding an identity provider to a data directory that holds `users/single-user/` logs that this data is not reachable by those people.
- **Messages about settings that moved now point at the Admin page.** The refusals for unattended sessions, scoped tokens and token proposals, the "not offered" message for a service, the welcome banner and the sync runner's unattended-session refusal tell you to ask your administrator, or to use the Admin page, instead of naming the organization config bundle.
- **A wildcard address never joins the Host allowlist, and `trusted_proxies` refuses wildcards.** A server bound to `0.0.0.0` or `::` no longer accepts requests addressed to that name, and `trusted_proxies` (from the bundle or `PRIVACYFENCE_TRUSTED_PROXIES`) refuses `*`, `0.0.0.0/0` and `::/0`.
- **On an organization server, Settings is the same page for administrators as for everyone else.** The install-wide privacy policy and the PII Detection Gate are no longer on Settings; their switches are now Admin actions (`POST /api/admin/toggle_pii_detection`, `toggle_pii_category`, `set_default_policy`, `set_category_policy`), each asking for a passkey, and `/settings/privacy` forwards to `/admin`. The Admin state carries the privacy rows and the usage stats, and the Admin page draws them in a later change. Desktop installs keep their own Privacy Filter on Settings.
- **Changing the install-wide privacy policy or the PII Detection Gate always asks for a passkey.** On an organization server these Admin actions no longer follow the step-up setting: they ask for a passkey even when step-up is off, like every other Admin change.
- **Breaking: organization servers read `org/org_bundle.json`, not `org_config.json`.** On the first start after the upgrade, PrivacyFence copies `org/org_config.json` and its two pin files (`org_config_signing_pubkey.txt`, `org_config_serial.txt`) to `org_bundle.json`, `org_bundle_signing_pubkey.txt` and `org_bundle_serial.txt`, and records the copy in `org/org_bundle_adopted.json`. The 6.x files are never changed, so going back to 6.x keeps working. If `org_config.json` is edited after the upgrade, the start logs a warning that it is ignored. The Docker image's health check and entrypoint accept either file name, and `scripts/build_org_bundle.py` now writes `org_bundle.json` by default. PrivacyFence 7 reads `org/org_bundle.json`, copied once from `org_config.json`, and never changes 6.x's files, so you can go back to the latest 6.x (6.10.0 or newer); the Admin page's changes, connections made through the relay, and bundles installed under 7 do not go back ([ADR 0263](docs/adr/0263-the-6-to-7-upgrade-is-reversible.md)).
- **Breaking: `build_org_bundle.py` builds desktop bundles only, and `sync_room_directory.py` writes a file to upload.** The bundle script writes app credentials and bookkeeping, signed as before. Every option that wrote an operational setting (services offered, file delivery, web push, sign-in restrictions, step-up, scoped tokens, audit forwarding, unattended sessions, Peek and Grist auto-provisioning) and every organization-mode option (`--mode org`, `--server-*`, `--idp-*`) is now hidden from `--help` and refused with a message saying where the setting went; nothing is written. That includes 6.12's `--enable-scoped-token-proposals` and `--disable-scoped-token-proposals` (AI token proposals are switched on at Admin → Scoped tokens) and 6.11's `--peek-auto-provision`, `--grist-auto-provision` and their related options, which became the Admin → Services switch with the addresses (`PRIVACYFENCE_PEEK_BASE_URL`, `PRIVACYFENCE_GRIST_SERVER_URL`, `PRIVACYFENCE_GRIST_PROVISIONER_URL`) and the key (`<key variable>` or `<key variable>_FILE`) on the server. An upgraded 6.11 server keeps its automatic accounts with the old addresses locked. `--merge` refuses an organization bundle and drops operational keys an older bundle still carries. `sync_room_directory.py --output rooms.json` replaces `--org-config`: it writes the room list as its own owner-only file for the Admin page, and no longer merges into or signs a bundle.
- **Operational settings move to `org/admin_config.json`, imported once from the bundle.** On the first start, PrivacyFence copies the settings an organization bundle carried (the services it offers, rooms, authz, step-up, scoped tokens, web push, download delivery, audit forwarding and the Peek and Grist options) into `org/admin_config.json`, logs how many it imported and records an `admin_config_imported` audit entry. Every reader, including the settings page and the `--*-oauth` and `--peek-release`/`--grist-release` commands, now sees the bundle, that file and the built-in apps composed together. A later start that finds the bundle still carrying those settings logs a warning that they are ignored, and installing such a bundle from the settings page says the same. A malformed `admin_config.json` refuses to start.
- **Organization servers sign in through the PrivacyFence relay when a service uses a built-in app.** The server proves it controls its host name by publishing the SHA-256 of a secret kept in `org/relay_token.txt` at `/.well-known/privacyfence-relay` (only while a service uses the relay), registers with `oauth.privacyfence.eu` by sending it the secret and renews daily. Until a registration has succeeded, a sign-in that would go through the relay is refused on the Connect page instead of sending the person to the provider. A server at `http://localhost` needs no registration.
- **Pre-releases publish the organization Docker image too.** An alpha, beta or release candidate now gets `ghcr.io/privacyfence/privacyfence-org:<exact version>` with the same build-provenance attestation. It gets no other tag, so `X.Y`, `X` and `latest`, and with them unattended upgrades, still only follow stable releases.
- **The live connector checks moved to a new runner and run in organization mode.** For contributors: `connector-live-check.yml` and `qa-record-fixture.yml` now run on `runner.privacyfence.eu` (label `privacyfence-live`) as the principal `qa-live` with the built-in apps, take their tokens from the QA organization server, and the weekly check also reports whether the OAuth relay's health endpoint answers.

### Fixed

- **Admin shows in the menu on the Passkeys page.** An administrator, including the single-user install's one person right after the first sign-in, saw no Admin item while on Passkeys; it was there on every other page.

## [6.13.0] — 2026-10-29

### Changed

- **A scoped token's "Let reads return personal data" box now covers Drive file content reads.** A routine whose token has the box ticked and a rule covering a Drive folder can read a file's text with `drive_get_file_content` even when the file holds personal data (a salary sheet, say); before, the call was denied with "needs a person's confirmation". The scan still runs and the audit log records what it found. Tokens without the box are unchanged ([ADR 0254](docs/adr/0254-the-reads-flag-of-a-scoped-token-covers-drive-file-content.md)).

## [6.12.0] — 2026-10-28

### Added

- **Claude can propose a scoped token for a routine.** Claude can now propose a scoped token for a routine with `privacyfence_propose_scoped_token`, built from what you approved in the session or from rules it names. You review and narrow it in **Settings → Scoped tokens**, confirm by typing its name, and copy the token yourself; Claude never receives it. Organization installs turn this on with `--enable-scoped-token-proposals`.

### Fixed

- **A stalled Google connection no longer breaks every later call.** When a Gmail, Drive, Calendar, Contacts, Tasks or Apps Script request timed out because the network had silently dropped an idle connection, every following request reused that dead connection and timed out too until PrivacyFence was restarted. The timed-out request still fails, but the next one now opens a fresh connection.
- **The Audit Log names a scoped token's calls.** Rows made with a scoped token showed "Unrecognised AI system" (Unknown); they now show the token's name, as the attested requester.
- **The scoped tokens list is readable at desktop width.** The Duplicate, Rename and Revoke buttons and the personal-data badges no longer squeeze a token's name, expiry and last-used dates into a narrow column; the badges now sit under the token's name.

## [6.11.0] — 2026-10-27

### Added

- **Peek accounts for everyone, in organization mode.** With `--peek-auto-provision` and a Peek provisioning key, each person who signs in gets a Peek account (or keeps their existing one) connected for them; their own Peek sign-in still wins, and `privacyfence-app --peek-release` revokes PrivacyFence's token when someone leaves.
- **Grist API keys for everyone, in organization mode.** With a self-hosted Grist, the Grist provisioner and `--grist-auto-provision`, each person who signs in and has a Grist account gets their Grist connection set up for them; a key they paste on /connect still wins, an existing Grist key is reused rather than replaced, and `privacyfence-app --grist-release` deletes the key PrivacyFence was given when someone leaves.
- **Choose who can open a restricted Peek page.** peek_grant_access and peek_revoke_access (each with an approval card), peek_list_grants and peek_list_versions; comments say whether a signed-in account wrote them, and peek_add_comment can target a version.

### Fixed

- **A big slack_search_messages sweep no longer overflows the client's tool-result limit.** Message texts are cut at 1,500 characters and, past about 60,000 characters in total, the oldest results are dropped; a final note entry says what was left out.
- **Peek pages publish again on current Peek servers.** peek_upload_page and peek_set_visibility use Peek's public, signed-in and restricted, and a new page is restricted unless you choose otherwise; a page password is refused with a message that says to restrict the page and grant access.

## [6.10.0] — 2026-10-27

### Added

- **Slack reads say what you have not read yet.** Channel history and thread reads mark each message unread, read or unknown against your own Slack read marker; a search does too when the agent asks for it with read_state, which costs one Slack request per conversation in the results. Search results now carry the thread_ts of a reply in a thread.
- **slack_get_read_state.** A new Slack tool returns whether up to 20 specific messages are unread, read or unknown, without reading them again, so an agent checks only the messages that matter instead of every search result. Auto-approved; it returns no message text.
- **What's new after an upgrade, in organization mode.** The first time you open PrivacyFence after your organization upgrades it, a strip under the header links to a What's new page listing the changes since the version you last used. Close the strip or open the page and it stays gone on every browser and device you sign in from.

### Changed

- **A scoped token holds its own rules.** On the New token form you add rules for that
  token, or copy one of your Auto-accept rules (Enter in the value field adds a new rule). They never auto-accept anything for your
  other AI clients, and changing or deleting an Auto-accept rule no longer changes a token.
  Existing tokens get their own copy of the rules they used the first time PrivacyFence
  starts after the upgrade. An older version cannot read tokens saved by this one: they stop
  working there, and that version's next token change deletes them.

### Fixed

- **`privacyfence_check_policy` no longer cites a rule that cannot cover the tool.** Tools that share an operation (Slack search and channel history both read messages) made a read-only rule, such as "Slack – my conversations: allow read", turn a search's verdict into `unknown` and appear among the rules the call depends on, although the search is always denied under it. The check now considers only rules whose covered tools include the tool asked about.
- **The personal-data refusal names every allowance a scoped token has.** It said a token could lift the personal-data check only for exports, downloads and page uploads; it now also names Gmail message and thread reads and Slack channel, thread and search reads, which "Let reads return personal data" covers.

## [6.9.1] — 2026-10-26

### Added

- **Miro connector.** List boards and tags, read a board's items and connector lines after review, and add or change sticky notes, cards, texts, shapes, frames and connector lines with approval, up to 20 at a time. Sign in with Authenticate… in Settings or on the connections page, with the Miro app your organization registered. Nothing is deleted.

### Fixed

- **Rule chips on the scoped tokens page keep the space before the resource name.** A chip such as "Peek — page my-page" showed the name run into the word before it.
- **Tool chips on the scoped tokens page keep the space before their status.** A chip such as "grist_list_tables · no rule needed" ran the tool name into the status text.

## [6.8.2] — 2026-10-25

### Fixed

- **A Slack search with no results is covered by "Slack — mentions of me".** A search for mentions that found nothing was denied under a scoped token, although it releases no message. It is now auto-accepted; a search that returns any message without a mention of you is still refused.

## [6.8.1] — 2026-10-23

### Fixed

- **`privacyfence_check_policy` suggests the Slack rules for mentions of you, your conversations and one-to-one DMs.** A Slack search or read now lists "Slack — mentions of me", "Slack — conversations I'm a member of" and "Slack — direct messages to me" where they could cover the call, not only the per-channel rule, without asking Slack. A search needs `member_only` for the conversations rule, and the suggestion says so.

## [6.8.0] — 2026-10-22

### Added

- **A Gmail label rule can allow archiving.** A rule on a label can carry the verb `move`, and `gmail_archive_message` is then auto-accepted only when the message already carries that label, checked by name against its live labels. Create a new scoped token after editing the rule; existing tokens keep the operations they were created with.
- **A scoped token can let email and Slack reads return personal data.** The New token form has a second checkbox, **Let reads return personal data**, for Gmail message and thread reads and Slack channel, thread and search reads that one of the token's rules covers. The scan still runs and the audit log records what it found.
- **Slack rules for mentions of you and for one-to-one DMs.** "Slack, mentions of me" covers a search whose every result @-mentions you and a thread in which at least one message does; "Slack, direct messages to me" covers one-to-one DMs.
- **A Gmail query rule.** "Gmail, query" takes one Gmail search expression, evaluated by Gmail against the message when it is read; a thread is covered only when every message matches.
- Slack search and channel history take a `minutes` window: an agent can ask for everything from the last hour across channels, DMs, group DMs and threads, newest first.
- **A Slack rule for conversations you are a member of.** "Slack — conversations I'm a member of" auto-accepts channel history and thread reads in any conversation you are in right now (checked with Slack on each call), with an optional list of channel ids it never covers, and a `member_only` search whose every result is from such a conversation.
- `slack_search_messages` takes `member_only` and `exclude_channels`, so a routine can sweep everything since its last run in a few requests instead of one per conversation.

### Changed

- A "Slack — mentions of me" rule saved with only read no longer auto-accepts searches; add search to it if you relied on that.
- **claude.ai, ChatGPT and Gemini Enterprise are verified without an admin step.** In organization mode, a client that registered only with its vendor's own redirect URI is shown as verified. Claude Code and other clients with a local redirect stay Not verified.

### Fixed

- The New token form shows the tools that need no rule while no rule is selected, so a token without rules can be created.
- Slack participant filters (`slack_list_channels`, `slack_list_group_chats`, `slack_search_messages` with `participant`) read conversation ids from Slack's channel objects.

### Removed

- The **AI systems** settings page and its per-registration pins. Pins are no longer read; an organization deployment can delete `org/agent_pins.json`.

## [6.7.0] — 2026-10-22

### Added

- **Organization admins get a Stats page in Settings.** It shows how many people have signed in, how many have connected each service, and how many auto-accept rules they keep per connector. It shows counts only, never who or which rule.

## [6.6.2] — 2026-10-22

### Changed

- `privacyfence-sync preflight` warns, per step, when a run can still be denied by the personal-data scan, and `privacyfence_check_policy` returns `pii_gate` and `pii_gate_detail` saying whether the scan applies and whether the token's allowance lifts it.
- The daemon log now says where a slow approval spent its time: a request whose preparation (personal-data scan, history lookup) took a second or more gets one line with each step's time, including how long it waited for a free worker; a dialog whose worker started late, a card page served before it was ready, a blocked event loop and a full worker pool are each logged too.

### Fixed

- **In organization mode, a new card no longer waits for other people's pending approvals.** Each request waiting on a person held one of the daemon's shared worker threads for up to 30 seconds. Once more people had an approval waiting than the daemon had threads (about 12 on an 8-core machine), the next request's card did not appear until one of those waits ended, often half a minute later.

## [6.6.1] — 2026-10-21

### Fixed

- On the Scoped tokens page, a tool's "covered by …" line wraps instead of running off the page when many rules are selected.
- A call refused because the personal-data scan found something, in an unattended session or with a scoped token, no longer says that no rule covers it. The message now names the categories found and says that a token's "carry personal data" allowance applies only to exports, downloads and page uploads, so a covered `salesforce_run_report` or `grist_get_records` is denied for that reason, not for a missing rule.

## [6.6.0] — 2026-10-20

### Added

- **Organization mode ships as a Docker image.** Each stable release now publishes `ghcr.io/privacyfence/privacyfence-org` for amd64 and arm64, with a Compose file that puts Caddy in front of it. See [Organization deployment with Docker](docs/org-mode-docker.md).
- **privacyfence-sync can start a Claude Code scheduled task.** A new `trigger` step starts a cloud scheduled task through its API trigger and passes it a short text, so a cheap scheduled recipe can watch a Drive folder and start Claude only when a new file arrives. The task's token comes from a `PRIVACYFENCE_*` environment variable that scripts never see.
- `privacyfence-sync permissions RECIPE` lists the auto-accept rules and the tools a recipe needs, `preflight` names the rule a step is missing, and `run --result-file PATH` writes a JSON file saying how the run ended (`ok`, `no_change`, `denied`, ...) so a scheduler can tell a quiet day from a full run; exit codes are unchanged. See [On a server, against organization mode](sync/README.md#on-a-server-against-organization-mode).
- `privacyfence_check_policy` returns `suggested_rules`: the scope, value and verb of the rules that would cover a call that would not auto-accept, derived from the call's own arguments, for scoped tokens too.
- Settings shows each scoped token's last use and last denial (with the tool that was denied).

### Fixed

- **Calendar invitations are now emailed to guests.** `calendar_create_event` created the event without asking Google to notify the attendees, so it appeared on their calendars but nobody got a mail. Creating an event with attendees now sends the invitation to all of them. Rescheduling already emailed everyone and is unchanged.

### Security

- The `certifi` floor was raised to 2026.10.19, covering GHSA-6q48-6c7w-9gw2, which affects every earlier release. The floor matters for `pip install privacyfence`, which resolves fresh from `pyproject.toml` and could previously land on 2024.7.4.

## [6.5.0] — 2026-10-20

### Added

- **Org mode's Connect page lists Jira Assets.** Assets uses the Jira and Confluence sign-in, so it had no row there and nothing said whether it was working. When the bundle switches Assets on, a **Jira Assets** row now says whether your Atlassian sign-in has the Assets permissions, and offers **Reconnect** when it was made before Assets was on.

### Changed

- **PrivacyFence reports the Atlassian accounts it caches to Atlassian's personal data reporting API, and erases the ones Atlassian says are closed or changed.** The Jira and Confluence name cache is reported once per cycle (7 days unless Atlassian asks otherwise) with the user's own sign-in, and an entry that has been neither fetched nor reported for a cycle and a day is erased, so a cached name never outlives its report. The Atlassian setup guide now also covers sharing the app (Distribution), without which only the app's creator can sign in.

- **The organization setup guide says which admin claim works with which identity provider.** `email` works everywhere with no setup; `groups` or `roles` work only once the provider puts them in the ID token. The guide now gives the setup and the value to pass for Google, Microsoft Entra ID, Okta, Keycloak, authentik and Auth0, and how to check a real ID token first.

### Fixed

- **Auto-accept no longer marks existing resources as deleted.** Only a lookup that worked and found no such resource now shows a value as deleted. A lookup that failed (a rate limit, a timeout, a connector error) shows the value as not looked up yet and tries again a minute later. Jira projects and Confluence spaces are now looked up by key, so a project or space past the first 50 is no longer shown as deleted. A Slack channel, Telegram chat or Salesforce report missing from a list that was cut off is no longer shown as deleted either.

## [6.4.0] — 2026-10-17

### Changed

- **The Jira "if I'm the reporter / assignee" and Confluence "if I'm the author" rules match your Atlassian account id.** They no longer compare your email inside a display name, so nobody can make issues auto-readable by naming themselves after you, and the Confluence rule now works. Installs with Jira pick the id up on their next start; installs with only Confluence need to sign in to Atlassian once more. ([ADR 0199](docs/adr/0199-jira-and-confluence-mine-rules-compare-atlassian-account-ids.md))
- **An install refuses an older organization bundle.** Bundles signed with `build_org_bundle.py --sign-key` carry a `serial` (`--serial N`, default the current time), and an install refuses a bundle with a lower serial than the highest it has accepted. Delete `org_config_serial.txt` to go back on purpose. ([ADR 0200](docs/adr/0200-an-organization-bundle-carries-a-signed-serial-and-an-older-one-is-refused.md))
- **privacyfence.eu sends security headers.** HSTS, a Content-Security-Policy, `X-Content-Type-Options: nosniff` and a Referrer-Policy. ([ADR 0201](docs/adr/0201-the-websites-security-headers-are-set-by-cloudflare-and-checked-from-the-repository.md))
- **Connectors are enabled by the organization config, all of them.** Telegram, Peek and Grist now need a section in the organization config too (`build_org_bundle.py --enable-telegram`, `--enable-peek`, `--enable-grist`; `--peek-base-url` and `--grist-server-url` imply theirs). Settings > Connectors and the organization sign-in page list only the connectors it enables and hide the rest. An install without a bundle lists none until an administrator adds the sections ([ADR 0196](docs/adr/0196-every-connector-is-offered-only-when-the-org-config-has-its-section.md)).

### Added

- **`privacyfence-sync` can export Jira Assets objects.** A recipe step `tool: assets_export_objects` with an AQL query and a `file_name` now works with a scoped token: the runner fetches the one-time download link, checks the SHA-256, and writes a header-only file when nothing matches, as for `jira_export_issues`. The rule it needs is a search rule on the Jira Assets schema.
- **An organization can turn the export tools off.** `download_delivery.allow_exports: false` in the organization config (`--no-exports` on `scripts/build_org_bundle.py`) leaves `grist_export_records`, `grist_export_sql`, `salesforce_export_report`, `jira_export_issues` and `assets_export_objects` out of the tool list and refuses them, so no export file is staged on the server. On by default; local mode is unaffected.
- **Export and import your personal settings.** From Settings > Auto-accept you can export your personal settings (always-allow rules and step-up level) to a file and import them on another install, to move from a desktop install to an organization server or back. Import previews every rule, only adds, and asks for your passkey when step-up applies.
- **Show IDs or names on Auto-accept and Scoped tokens.** A "Show IDs" toggle on both pages switches a rule's folders, projects, channels and so on between their names and their raw IDs. An ID that a live lookup could not find, most likely because it was deleted, is shown in red. Drive items now name their origin: `My Drive: Reports` or `<Shared Drive name>: Reports`.

### Fixed

- **Deleting an auto-accept rule removes it from scoped tokens.** A scoped token no longer keeps the id of a deleted rule, so adding the same rule again does not give it back its old access. The token's other rules and tools are unchanged ([ADR 0198](docs/adr/0198-deleting-an-auto-accept-rule-removes-it-from-scoped-tokens.md)).
- **Adding an auto-accept rule checks the value.** A Drive folder, Slack channel, Jira project, calendar, task list, ... given by its name or title, or by something that is not an id, is now refused with a message saying which id to enter, in Settings, in organization Settings and through `privacyfence_propose_policy_change`, instead of being saved as a rule that never matches.

## [6.3.0] — 2026-10-16

### Added

- **Salesforce: create and update records.** One at a time or up to 200 of one object type in one approval, all or none. Updates show each field's current and new value; nothing deletes. An object-type "Always allow" rule can hold the add and update verbs.
- **`privacyfence-sync preflight`.** Tells you, before a scheduled run, whether your token can call each step of a recipe and whether an auto-accept rule covers it, without moving any data.
- **Jira Assets connector (read-only, off by default).** Browse schemas and object types, search objects with AQL, read an object with its linked objects and connected Jira tickets, and export objects to CSV or JSON. Switching it on asks for one extra Atlassian consent. It needs the site's Assets workspace id, set in the bundle (`--atlassian-assets-workspace-id`) or in settings (`connectors.assets.workspace_id`). Review cards say when they cut attributes or values, and connected tickets always need your approval.
- **Scoped tokens can be renamed.** Rename on the Scoped tokens page changes only the token's name; the token itself, its rules, tools and expiry stay the same, so clients using it keep working.

## [6.2.0] — 2026-10-15

### Security

- **macOS: the installer runs its own copy of the setup script and skips setup when the app bundle is not owned by root.**
- **Linux: separating an install refuses a daemon program that a non-root account can modify, and the password prompt now names what it is for and only ever starts, stops or restarts the service or sets it up for your account.** `--daemon-exec` must be root-owned along its whole path, e.g. `/opt/privacyfence/venv/bin/privacyfence-app`; paths containing `&`, `|` or `\` also render correctly in the installed service file.
- **An approval now covers exactly the request and content the card showed.** A repeated call with any different argument, or whose content changed, gets a new card, so an approved message can no longer be swapped for another one.
- **`trusted_sender_domain`, `approved_recipient_domain` and `to_is_myself` rules read the real email address**, so a display name such as `"CEO <ceo@trusted.com>" <attacker@evil.com>` no longer matches.
- **`verify_audit_log.py` now reports a forged line placed after chained entries, a removed week, and entries cut from the end of the log** (unless the chain-state file was edited too).
- **Organization mode: the first time an MCP client signs in for you, PrivacyFence shows which client is asking and where it returns, and issues nothing until you allow it.**
- **Organization mode: connecting Google, Slack, Atlassian or Grist, and signing in, must be finished in the browser that started them.**
- **Organization mode: the identity-provider check for an approval starts only from the approval card.**
- **Hostile client names and connector values can no longer break the Settings page or the approval card's markup.**
- **On a computer shared by several people, the live Settings updates go only to the owner, and the sign-in link no longer redirects to other sites.**
- **Large or malformed Excel attachments are refused before they are read.**
- **Raised minimum versions of `pypdf`, `PyJWT` and `urllib3` for `pip install privacyfence`, to releases without known advisories.** `cryptography` and `certifi` minimums are raised too.
- **Jira and Salesforce CSV exports start formula-looking cells with `'` so a spreadsheet shows them as text.**
- **`privacyfence-sync`: scripts no longer see a token passed with `--token-env`, and a download path outside the work folder is refused.**
- **Claude Desktop extension: it now connects only to a PrivacyFence on this computer whose files belong to PrivacyFence's own service account.** On a separated install the daemon removes a control socket another account left in the shared folder instead of running without one.

### Fixed

- **A rule added in Settings now resolves the pending approvals it covers right away.**
- **The docs and privacyfence.eu now list all three tools marked destructive, name Grist and Peek wherever they list the services PrivacyFence connects to, and say which installers are signed.** downloads.privacyfence.eu no longer keeps request logs ([ADR 0186](docs/adr/0186-the-download-worker-keeps-no-request-logs.md)).

### Changed

- **Auto-accept rules now use nine verbs: read, download, search, add, update, restructure, move, send and delete.** Grist and Peek verbs no longer carry bracketed labels. The older verb names are still accepted wherever a verb is typed.
- **Each scope now has one auto-accept rule.** Adding verbs to a scope that already has a rule extends it, and existing rules are merged automatically on upgrade (the old settings file is kept as `settings.yaml.pre-scope-rules.bak`). Scoped tokens keep exactly the access they had. Downgrading is not supported: an older version ignores the merged rules and drops them if it saves rules; restore the backup file instead.
- **Personal data in exports, file downloads and Peek uploads is now allowed per scoped token instead of per rule.** Tokens that used such a rule keep it; calls made without a token always stop for review when personal data is found.
- **The Settings "Add a rule" form now explains and checks move rules.** A move is auto-accepted only when both its source and destination are in the same rule, so a Drive folder or task list rule naming a single id could never match. Ticking Move now shows a hint, and "Add rule" stays disabled until the Value field holds at least two comma-separated ids.

### Added

- **A rule's verbs can now be edited on the Auto-accept page.**
- **Scoped tokens can be duplicated.** Duplicate fills the New token form from an existing token, with a numbered name. The token form now lists only the tools the selected rules cover, plus the tools that need no rule.

## [6.1.1] — 2026-10-12

### Fixed

- **`privacyfence-sync` no longer drops a step that takes more than 5 seconds.** A step whose tool call stayed silent that long, such as downloading a 10 MB Drive file, ended with "the server refused the connection" even though the server was still working. The connection now allows up to 5 minutes of silence, as the MCP client's own defaults do.

## [6.1.0] — 2026-10-12

### Added

- **Copy a Drive file into another folder.** The new `drive_copy_file` tool copies a file after your approval; folders cannot be copied. A Drive folder rule auto-approves a copy only when it has the new *copy* verb and names both the file's folder and the destination.
- **Drive version history.** `drive_list_revisions` lists a file's saved versions with when and by whom each was saved, filtered by date, without a card; `drive_get_revision_content` reads an earlier version's text after review, and the rules that already let the AI read a file also cover its earlier versions. Google does not say which cell an edit changed, so the AI compares versions itself.
- **A `stable` branch that follows the latest stable release.** Each stable release moves it to the release's commit, so adding the plugin marketplace as `privacyfence/privacyfence#stable` in Claude Cowork or Claude Code gets the latest stable `privacyfence-sync` plugin instead of whatever is on `main`.

### Fixed

- **Device serial numbers no longer count as credit card numbers.** A 13-digit serial such as `1912401001297` in a Salesforce report's notes passed the card checksum by chance and raised the personal-data confirmation. A number now also needs a length a card starting with that digit can have, so a 13-digit run counts only when it starts with 4, 5 or 6.

## [6.0.0] — 2026-10-12

### Added

- **Update a rule that predates newer tools.** When a release adds a tool to a verb a saved auto-accept rule already has (for example `grist_import_csv` under a Grist document rule), Settings → Auto-accept now says "Newer tools aren't covered yet" on that rule and offers **Update rule**, which adds just those tools after you confirm (and use your passkey, where one is required). Rules are never widened without that click.
- **A personal-data checkbox on export, Drive folder and Peek page rules.** On the Grist document, Salesforce report, Jira project, Drive folder and Peek page scopes of the Auto-accept "Add a rule" form, ticking it saves a rule that lets matching exports, file downloads and page uploads move personal data without a prompt. It works the same on a local and an organization-managed install, and the org audit entry says "personal data allowed". A Drive download that comes back inline in the tool result keeps the check.
- **A Peek page rule in Settings.** A `Peek — page` rule names page slugs: *read* covers `peek_get_comments` and `peek_get_stats`, *update* covers new versions of those pages through `peek_upload_page` (never a brand-new page).
- **`jira_export_issues` writes a JQL search to a file.** Every issue a query matches, up to 10,000, goes to a CSV or JSON file after one approval, with the standard columns and any extra fields you name; the result holds only counts and a SHA-256. A "this project" search rule covers it, and a query that matches nothing returns without a card.
- **`salesforce_export_report` can write the shown text and currency too.** `cell_format: both` writes each column's raw value, its shown text as `<column>.label`, and `<column>.currency` for money columns.
- **`grist_update_csv` can clear values.** With `clear_empty: true`, an empty CSV cell clears the value in Grist instead of leaving it unchanged. The approval card counts the cells to clear.
- **`privacyfence-sync` runs a data-sync recipe with no AI model.** A separate package (`pip install privacyfence-sync`) that calls the export tools, runs your own scripts on the files, writes back to Grist and publishes a dashboard on Peek, unattended, against a local daemon or an organization server. See [`docs/privacyfence-sync.md`](docs/privacyfence-sync.md).
- **A `privacyfence-sync` Claude plugin with a recipe-writing skill.** Listed in the repository's plugin marketplace and attached to each stable release as `privacyfence-sync-plugin.zip`, it lets Claude write the recipe, its scripts and the list of rules you need.
- **Scoped tokens for AI clients, in both modes.** Settings → Scoped tokens creates a named bearer token for `/mcp` that expires (90 days by default) and is limited to chosen auto-accept rules and tools. A call outside its scope is denied at once and never raises an approval card, and the audit log names the token. In organization mode the administrator turns it on with `--enable-scoped-tokens` and caps the lifetime with `--scoped-token-max-days`.
- **`privacyfence-app --revoke-scoped-tokens PRINCIPAL_ID`** revokes every scoped token of one person, for the administrator who offboards them.

### Changed

- **Exports work on an organization-managed install.** `grist_export_records`, `grist_export_sql`, `salesforce_export_report` and `jira_export_issues` no longer refuse there: after approval they return a one-time download link instead of saving a file, unless your organization turned off `download_delivery.allow_disk_staging`.

## [5.9.1] — 2026-10-11

### Changed

- **Grist rule verbs name the CSV and export tools.** On Settings → Auto-accept, the Grist document rule's chips now read "read (records, export, SQL)", "create (add records, import CSV)" and "update (records, CSV)". The rules already covered `grist_export_records`, `grist_export_sql`, `grist_import_csv` and `grist_update_csv`; the old labels did not say so.

### Fixed

- **Grist columns added to an existing table are now data columns.** `grist_add_columns` could leave an "empty column" that PrivacyFence cannot write to until you chose "Convert to data column" in Grist's web interface. The columns now arrive as data columns.
- **`grist_update_csv` with rows that change different columns.** Grist refuses a bulk update whose records change different sets of columns, so every such batch failed with nothing written. Updates are now sent one set of columns at a time, which also fixes `grist_update_records`. When nothing was written, the error no longer says a rerun finishes the rest.

## [5.9.0] — 2026-10-11

### Added

- **A whole Grist table to a file in one approval.** `grist_export_records` writes every record of a table, optionally filtered, to a CSV or JSON file on your computer. The assistant gets back only the row count, the columns and the file's SHA-256.
- **A whole Salesforce report to a file.** `salesforce_export_report` pages through the report internally and writes it to a CSV or JSON file after one approval. It takes the same `columns` and `filters` as `salesforce_run_report`, so an incremental pull such as `LAST_UPDATE` since a date needs nothing new.
- **One read-only Grist query to a file.** `grist_export_sql` runs one `SELECT` over a document, so a join across tables needs one approval, and writes the result to a CSV or JSON file. Grist runs SQL only for people who can copy the whole document.
- **Peek connector.** List your Peek pages, read their comments and visit counts after review, and publish pages and new versions, change who can open them, rename, comment on and delete them with approval. Connect with Peek's own sign-in from Settings, the connections page in organization mode, or `privacyfence-app --peek-login`; an organization bundle can pin the Peek server with `--peek-base-url`. Posting comments needs a Peek server with the account comment endpoint.

## [5.8.1] — 2026-10-11

### Fixed

- **Grist columns added by the assistant can be filled.** grist_add_columns and grist_create_table now create data columns. Before, Grist made them empty formula columns, and PrivacyFence refused every write to them.
- **grist_update_csv can match rows by the Grist record id.** Use `id` as the key column to update a table that has no other unique column in one CSV call.

## [5.8.0] — 2026-10-11

### Changed

- **Clearer Grist rule verb.** On Settings → Auto-accept, the Grist document rule's `create` chip now reads "create (add records)", so it is clear that it covers adding records.

### Added

- **Grist bulk import and update from CSV.** grist_import_csv adds a CSV file's rows to a table and grist_update_csv updates records matched by a key column, up to 20000 rows in one approval.

### Fixed

- The Auto-accept page now shows the title of a Salesforce report or a Grist document instead of its raw ID. Salesforce reports are looked up by ID, so a 15-character ID and reports beyond the first 200 resolve too.
- The PII check no longer flags the digits of a decimal number as a credit card number or a Hungarian tax ID. Long converted amounts in a Grist, Salesforce or spreadsheet read (such as 14908.8288798133) used to raise the PII confirmation on every read.
- Stopping PrivacyFence with a settings or approvals tab open no longer waits two seconds for
  the tab's live-update connection: the connection now ends as soon as the web server is asked
  to stop.

## [5.7.0] — 2026-10-10

### Added

- **Grist connector.** List tables and columns, read records after review (a large table page by page), and add or update records and add tables and columns with approval, on getgrist.com or a self-hosted Grist. Connect with your own Grist API key, or, when your organization registered a Grist OAuth app, sign in with Authenticate… in Settings or on the connections page. Nothing is deleted.

## [5.6.1] — 2026-10-10

### Fixed

- A "Read auto-accept" grant on a Jira project now also covers `jira_search_issues_with_fields` when every returned issue is in an approved project. Before, that search always showed a review card.

## [5.6.0] — 2026-10-10

### Added

- **Salesforce reports past 2,000 rows.** `salesforce_run_report` takes `page_by`, a column with a unique value per row, and reads the whole report page by page with a cursor, each page one report run; a grouped report is read as one table. A column that is not unique or cannot be paged fails with no rows, and `salesforce.report_max_pages` (default 50) caps the runs one read may use.
- **Jira fields.** `jira_list_fields` finds a field's id and JQL name from the name shown in Jira. The new `jira_search_issues_with_fields`, and a new `fields` parameter on `jira_get_issue`, return custom and other extra fields after you review them. `jira_search_issues` is unchanged and now downloads only the fields it returns.

### Fixed

- With an approvals tab or MCP client still connected, stopping the web server left it serving
  those connections until the process exited. It now gives open event streams two seconds to
  finish, then closes them.

### Security

- **Salesforce and Confluence.** A report id is checked to be a Salesforce id before a report runs, so a crafted id can no longer turn a report run into a different query; record ids in `salesforce_get_record` are checked the same way. Confluence page ids must be numeric, and attachment ids must look like Confluence attachment ids, for the same reason.
- **Claude Desktop extension.** The `.mcpb` shim moves to `@modelcontextprotocol/sdk` 1.31.0, past a published advisory, along with patched `hono` and `proxy-addr`.

## [5.5.0] — 2026-10-01

### Added

- **Jira and Confluence show people by name, and the agent can @mention them.** @mentioned people and Confluence page authors appear by name instead of as account ids, through a shared cache that looks each person up once a week at most. New `jira_find_users`, `confluence_find_users`, `jira_refresh_user_cache` and `confluence_refresh_user_cache` tools find people and refresh their names. The agent can @mention people in Jira comments and descriptions and in Confluence pages, and assign Jira issues, and the approval card names each person.

## [5.4.0] — 2026-10-01

### Added

- **Narrower Salesforce report runs.** salesforce_run_report can return only some of a report's columns, add filters for one run (such as a list of opportunity IDs), or return totals only, without changing the saved report. It now asks Salesforce for detail rows explicitly, and says when Salesforce cut a report off at 2,000 rows.

- **Organization deployment guide: automatic upgrades and IP hardening.** Two optional sections in the org-mode setup guide: a nightly systemd timer that upgrades to the latest stable release and falls back to the previous version if the daemon does not come back, and how to limit the MCP endpoints to Anthropic's addresses at the proxy and close unused ports with `ufw`, including what port 80 is still needed for.

### Changed

- Every connector tool now describes each of its parameters, says what it returns (fields, limits and paging), and names the related tool to use instead, so AI clients choose and call the right tool more often.

### Fixed

- **Jira.** The minimum `atlassian-python-api` is now 4.0.0, the first release with the `Jira.enhanced_jql` call that `jira_search_issues` pages with; 3.41.x lacks it.
- **Gmail.** Attachments in message and thread results are now objects instead of strings, so reading a message or thread no longer fails when it has attachments, `gmail_list_messages` and `gmail_list_threads` now read up to `max_results` across pages, and `gmail_update_filter` creates the replacement filter before deleting the old one (and leaves the original in place if either step fails).
- **Drive.** `drive_list_files`, `drive_list_folder` and `drive_list_shared_drives` now read up to `max_results` items across pages instead of only the first page.
- **Tasks:** `tasks_list_tasks` reads up to 100 tasks across pages and, with `show_completed`, includes tasks completed in Google's own Tasks, Gmail and Calendar apps. `tasks_update_task` can now remove notes or the due date (`clear_notes`, `clear_due`), and `tasks_move_task` moves the task natively, so it keeps its id, status and subtasks.
- **Calendar.** `calendar_list_events` now reads up to `max_results` events across pages and an empty `time_min` means now instead of the oldest events first; time arguments that are not RFC 3339 date-times, an end time not after the start, and a bad working-location date or location are rejected before approval is requested; `calendar_get_event_details` no longer advertises attachments it does not return.
- **Contacts.** `contacts_list` now applies `source` while paging, so a narrow source no longer drops matches; `contacts_search` no longer falls back to a full scan when a search simply finds nothing (and its fallback no longer returns directory-only contacts for `source="personal"`); and invalid `emails`/`phones` JSON is now rejected with an error instead of being silently ignored.
- **Apps Script and Telegram.** `apps_script_list_projects` and `apps_script_get_execution_log` now read up to `max_results` items across pages, `telegram_search_messages` results include `chat_id` (the value `telegram_get_messages` takes), and `telegram_list_chats` results include each chat's `username`.
- **Slack.** `slack_list_dms` and `slack_list_group_chats` now apply the participant filter while paging, so `max_results` bounds the matches returned instead of the conversations searched, and `slack_search_messages` with a participant and a query reads up to two history pages per conversation, so a match just past the newest page is found. `slack_get_channel_history` and `slack_get_thread_replies` now take a `cursor` and return `next_cursor`, so a client can page past the first result instead of being told to "use a larger limit".
- **Jira and Salesforce.** `jira_search_issues` now reads up to `max_results` (up to 500) across pages instead of only the first page, and `salesforce_search` without `object_types` now honours `max_results`; its description now says which fields each shape returns.
- **Confluence.** `confluence_list_spaces`, `confluence_list_pages` and attachment lookups now read across pages (up to 1000 spaces or pages, 500 attachments, so `confluence_download_attachment` finds attachments past the 50th), `confluence_search` no longer breaks on queries containing double quotes or backslashes, and `confluence_update_page` accepts a new title, a new body or both, keeping whatever you omit, so an empty body can no longer clear a page.

## [5.3.0] — 2026-09-30

### Added

- **Gemini Enterprise on privacyfence.eu.** [privacyfence.eu/ai-agents/gemini-enterprise](https://privacyfence.eu/ai-agents/gemini-enterprise/) says how Gemini Enterprise connects to an organization deployment, what it asks before a write, what it can do with files and how it is named on the approval card. Gemini Enterprise is listed with the other tested clients on the homepage and the FAQ.
- **ChatGPT on privacyfence.eu.** [privacyfence.eu/ai-agents/chatgpt](https://privacyfence.eu/ai-agents/chatgpt/) says how ChatGPT desktop connects on your own computer and ChatGPT in Developer Mode through an organization deployment, what it asks before a write, what it can do with files and how it is named on the approval card. ChatGPT is listed with the other tested clients on the homepage, Enterprise and the FAQ, and the Gemini Enterprise page now lists its limits first.

- **GDPR and comparison pages on privacyfence.eu.** [privacyfence.eu/gdpr](https://privacyfence.eu/gdpr/) maps the GDPR principles to what PrivacyFence does and what stays with you, and lists the facts a DPIA will ask for. [privacyfence.eu/compare](https://privacyfence.eu/compare/) compares PrivacyFence with [Claude's built-in connectors](https://privacyfence.eu/compare/claude-connectors/) and with [general-purpose MCP gateways](https://privacyfence.eu/compare/mcp-gateways/), with sources and the date checked. Both are linked from the footer.

- **The GDPR and comparison pages are linked from the site's own pages, and `llms.txt` lists them.** The homepage, security, enterprise, FAQ, how-it-works and AI agent pages now link to them, and the docs and README name ChatGPT and Gemini Enterprise next to the Claude clients.

- **Better signals on privacyfence.eu for search engines.** Each connector page ends with an "Other connectors" block linking the rest, [How it works](https://privacyfence.eu/how-it-works/) and [Download](https://privacyfence.eu/download/) link the [FAQ](https://privacyfence.eu/faq/), the AI agent, comparison and connector pages carry breadcrumb data, the homepage and download page list the [Glama](https://glama.ai/mcp/servers/privacyfence/privacyfence) listing, and `sitemap.xml` gives each page a last-modified date taken from git history.
- **`glama.json`** at the repository root, which claims the Glama listing for its maintainer.
- **A tool catalog for MCP directories.** `python -m privacyfence.catalog_server` lists every PrivacyFence tool over stdio without any credentials and answers every call with a message to install PrivacyFence, so Glama can check and grade its listing. It is not a way to run PrivacyFence.

### Changed

- **Clearer pages on privacyfence.eu.** Shorter page titles and descriptions, and a new FAQ answer, [Is PrivacyFence an MCP gateway?](https://privacyfence.eu/faq/#mcp-gateway)
- **`LICENSE` is now the verbatim Apache License 2.0.** It had drifted from the official text in about a dozen places (a shortened "Contribution" definition, a reworded end of section 4, "exemplary" for "consequential" in section 8, and a filled-in notice in place of the appendix), so GitHub showed the license as "Other". The terms are unchanged in intent; the copyright line stays in `NOTICE`.
- **A fuller download page.** [privacyfence.eu/download](https://privacyfence.eu/download/) now lists the system requirements, what each installer puts on your computer, and the next steps after installing, with links to the install guides.

## [5.2.1] — 2026-09-29

*Supersedes 5.2.0, which was never published. GitHub started the `v5.2.0` release build twice,
and the two runs each uploaded half of the files, so no release was created. 5.2.1 carries all of
5.2.0's changes, and a release build now cancels a duplicate run of itself
([ADR 0111](docs/adr/0111-a-duplicate-release-run-cancels-itself.md)).*

### Added

- **Gemini Enterprise (organization deployments).** Gemini Enterprise connects to an organization deployment as a custom MCP server data store, set up by registering its client through `/register`. [Connect Gemini Enterprise](docs/connect-gemini-enterprise.md) has the steps, including the 100-action limit and what Gemini Enterprise can do with files ([ADR 0110](docs/adr/0110-gemini-enterprise-is-registered-through-the-existing-register-endpoint.md)).
- **Organization mode: Gemini Enterprise on Settings → AI systems.** An admin can now pin a Gemini Enterprise registration to Gemini Enterprise, and a registration named "Gemini Enterprise" is attributed to it in approval cards and the Audit Log without a pin ([issue 393](https://github.com/privacyfence/privacyfence/issues/393), [ADR 0109](docs/adr/0109-gemini-enterprise-is-matched-by-its-admin-registered-name.md)).
- **Listed on the official MCP registry.** Each stable release now publishes the Claude Desktop extension to the MCP registry as `io.github.privacyfence/privacyfence`, and attaches `PrivacyFence.mcpb` to its GitHub Release on its own, because the registry only accepts a package hosted there. The DMG still carries it too ([ADR 0112](docs/adr/0112-stable-releases-are-listed-on-the-mcp-registry-with-the-mcpb.md)).

### Changed

- **The AI client is told when a Google file isn't shared with you.** When Google Drive, Docs, Sheets, Gmail, Calendar, Contacts, Tasks or Apps Script answers that an item doesn't exist or isn't shared with the connected account, the AI client now gets that reason, and the account's address where PrivacyFence knows it, instead of "Tool call failed. See the PrivacyFence log for details." [#799](https://github.com/privacyfence/privacyfence/issues/799)
- **PyPI links point at privacyfence.eu.** The Documentation and Changelog links on the PyPI project page now open [privacyfence.eu/docs](https://privacyfence.eu/docs/) and [privacyfence.eu/releases](https://privacyfence.eu/releases/) instead of files on GitHub.
- **The Claude Desktop extension says it needs the PrivacyFence app.** Its description and its "daemon did not start" error now point to [privacyfence.eu/download](https://privacyfence.eu/download/) for macOS, Windows and Linux, instead of describing a macOS-only, hand-configured setup.

### Fixed

- **Organization mode: a downloaded file's link no longer reads like a saved file.** When a Drive file or a Gmail or Confluence attachment is too large to return inline, the tool result now says plainly that nothing was saved (the `destination_dir` argument is ignored on an organization-managed install) and that the file is only at the one-time link, for the AI client to fetch or pass to the user. Gemini Enterprise had treated the `~/Downloads` path it passed as the file's location.
- **A Google read no longer fails when its connection drops.** When Google or a network device had already closed the connection a Gmail, Calendar, Drive, Docs, Sheets, Contacts, Tasks or Apps Script read was about to use (seen as "EOF occurred in violation of protocol"), the read failed and the AI system said it couldn't read the data. PrivacyFence now retries such a read once on a new connection, without a second approval. PrivacyFence never retries a write, so a retry can't create a second draft or event ([#800](https://github.com/privacyfence/privacyfence/issues/800), [ADR 0105](docs/adr/0105-a-google-read-is-retried-once-when-its-connection-drops.md)).
- **Organization mode: sign-in from an AI client that uses a popup.** An AI client that opens the sign-in in a popup and reads the result back from it (Gemini Enterprise does) never finished connecting: PrivacyFence's `Cross-Origin-Opener-Policy` header on `/authorize` and `/oauth/idp/callback` cut the popup off from the page that opened it. Those two redirect-only paths no longer send it ([ADR 0108](docs/adr/0108-oauth-sign-in-popups-keep-their-opener-and-basic-clients-need-not-repeat-their-id.md)).
- **Organization mode: AI clients that authenticate with HTTP Basic.** A client that sends its client ID and secret only in the `Authorization` header, as OAuth allows, was refused at `/token` with "Missing client_id", and could not revoke its tokens. Both now work ([ADR 0108](docs/adr/0108-oauth-sign-in-popups-keep-their-opener-and-basic-clients-need-not-repeat-their-id.md)).

## [5.1.0] — 2026-09-28

### Added

- **ChatGPT desktop, with a local install.** The ChatGPT app for macOS connects to PrivacyFence on
  your own computer as a Streamable HTTP server, with the token from **Settings → AI clients** or
  **Copy AI Client Token** in the companion's menu. Checked end to end with a personal plan: reads,
  gated writes, and downloads and uploads through one-time links. [Connect ChatGPT](docs/connect-chatgpt.md)
  has the steps, and **Settings → AI clients** shows them too.
- **ChatGPT (Developer Mode, with an organization deployment).** ChatGPT on the web connects to an
  organization deployment's `/mcp` as a Developer Mode app, signing in with OAuth, and has been
  checked end to end with a personal ChatGPT plan: reads, gated writes on PrivacyFence's approval card, and files through
  one-time links, which ChatGPT's code sandbox uses with no allowlist to set up.
  [Connect ChatGPT](docs/connect-chatgpt.md) has the steps, what ChatGPT asks before PrivacyFence's
  card, and how uploads and downloads work. ChatGPT is now recognised by the name it registers
  with, `ChatGPT`, so its cards name it without a pin; the unobserved `openai-mcp` guess is gone
  ([ADR 0103](docs/adr/0103-chatgpt-is-matched-by-its-registered-name.md)).
- **`gmail_get_message` can return the HTML version of a message.** Pass `include_html: true` to
  get `body_html` alongside `body_text`. The approval card says the HTML is included, and your
  body privacy setting applies to it too
  ([#783](https://github.com/privacyfence/privacyfence/issues/783)).
- **An AI agents section on privacyfence.eu.** A new **AI agents** menu leads to
  [privacyfence.eu/ai-agents/](https://privacyfence.eu/ai-agents/), with one page each for Claude
  Desktop, Claude Code and claude.ai: how the client connects in local mode and in an organization
  deployment, what it asks you before PrivacyFence's own approval card, how files reach it, and how
  it is named on the card. Each page's **Set it up** button opens the client's setup doc, and the
  "Works with" list on the homepage, Enterprise and FAQ links each client to its page.
- **Copy your AI client token without a terminal.** The companion's menu has **Copy AI Client
  Token** (on Linux, the **Copy AI client token** action of the PrivacyFence Applications-menu
  entry), which puts the token Claude Code and other directly connected MCP clients need on your
  clipboard. Settings has a new **AI clients** section with the `/mcp` URL, the header format, the
  `claude mcp add` command, a **Copy token** button that asks the companion to copy it (the token
  never passes through the web page), and **Rotate token**, which asks for your passkey when
  passkeys are required ([#795](https://github.com/privacyfence/privacyfence/issues/795),
  [ADR 0104](docs/adr/0104-the-companion-copies-the-ai-client-token.md)).

### Fixed

- **An approved upload no longer fails after its approval waited.** In organization mode, and for
  any AI system without the PrivacyFence extension, a file upload (`drive_upload_file` with an
  `upload_id`, or an `upload:` Gmail attachment) whose approval card was still waiting when the
  AI system asked failed after you approved it, with "the upload expired or was already used". The
  uploaded file is now kept until the approved upload runs, for up to 20 minutes
  ([#793](https://github.com/privacyfence/privacyfence/issues/793),
  [ADR 0102](docs/adr/0102-an-upload-slot-is-consumed-after-the-gate-not-before.md)).
- **Signature images show up in drafts.** A Gmail signature that embeds its images (a logo, social
  icons) instead of linking to them lost every image when a draft was created with
  `include_signature`. PrivacyFence now attaches them the way Gmail's own compose window does,
  copying them from your most recent sent mail. If one can't be found there, its description is used instead, and the
  approval card says so ([#783](https://github.com/privacyfence/privacyfence/issues/783)).
- Images in an HTML-only email or signature now appear in its plain-text version as
  `[image: description]`, the way Gmail shows them, instead of disappearing.
- **`drive_get_file_content` reads PDFs and Office files.** A PDF, Word, PowerPoint or Excel file
  now comes back as its text instead of a note saying to download it, so an AI system can read a
  document without a download link. A scanned PDF has no text to return, and the result says so.
- **claude.ai setup now covers file transfers.** In organization mode, claude.ai can move a file
  larger than about 75 KB, or upload anything, only if the deployment's host is on claude.ai's
  **Settings → Capabilities → Domain allowlist**. Without it, the file is approved and claude.ai
  then cannot reach it. [Connect claude.ai](docs/connect-claude-ai.md) now includes this step.

## [5.0.0] — 2026-09-28

PrivacyFence now tells AI clients the truth about every tool: reads are read-only, writes are writes.
Each Claude client has its own setup page, a request still waiting for your approval no longer goes
ahead before you decide, organization deployments work from a phone, and the app looks like the
website.

### Added

- **Ask for your passkey on more of your own approvals.** **Settings > General > Security >
  Passkey required for** lets anyone widen which approvals need their passkey, for example to
  every read, not just writes and reads with personal data. The organization's configuration (or
  `step_up.scope` in `config/settings.yaml` on a desktop install) stays the minimum: rungs below it
  are shown locked, and nothing on the page can go under it. In an organization every member gets
  this control, not only administrators. See ADR 0091.
- **Organization deployments can notify your phone when an approval is waiting.** Allow
  notifications when the Approvals page offers them, and a push notification arrives even with the
  page closed; tapping it opens your approvals. It only ever says "1 approval pending" (or "N
  approvals pending"), never what the request is, and it travels encrypted through your browser's
  push service (Apple's, Google's, Mozilla's or Microsoft's). On an iPhone or iPad, add PrivacyFence
  to your Home Screen first; the page tells you how. Signing out stops these notifications on that
  browser, and so does someone else signing in on it; your other devices keep receiving them.
  Administrators can turn this off for the whole organization with `build_org_bundle.py
  --no-web-push`. Desktop installs are unchanged: their notifications still never leave the
  machine. See ADR 0081.
- **The organization app can be installed to a phone's Home Screen** or as a desktop app, and
  opens straight to your approvals.
- **Deny with a note.** Next to Deny on the approval card, **Deny with a note…** opens a small
  panel where you can tell the AI system why, or what to do instead: pick one of four reasons
  (Stop — don't retry, Wrong target, Change the content, Try another way), type up to 500
  characters, or both, then **Deny and send**. Only the AI system that made the request receives
  it, and it is not kept in the audit log. Deny itself is still one tap, and Esc still denies (with
  the panel open, the first Esc closes it and keeps what you typed). Ctrl+Enter or Cmd+Enter in the
  note sends it. On the approvals list, **Deny selected with a note…** does the same for every
  selected request at once, sending each the same note (**Deny 3 and send**); the row's **Deny**
  and **Deny selected** still send no note.
- **A setup page per AI client.** The documentation has one page each for Claude Desktop, Claude
  Code and claude.ai: how to connect it in local mode and to an organization deployment, how it
  handles files, what it asks before PrivacyFence's own approval card, how it is identified, and
  what to do when it does not connect. The install pages and the organization guide link there
  instead of repeating the steps.

### Changed

- **Organization mode sends downloads over about 75 KB as a link, not inside the tool result.**
  claude.ai and Claude Desktop truncate a tool result over about 150,000 characters, so a 1.7 MB
  PDF returned inline arrived cut short and the task failed
  ([QA of 5.0.0a2](https://github.com/privacyfence/privacyfence/issues/46#issuecomment-5865753049)).
  `--downloads-inline-max-bytes` (`download_delivery.inline_max_bytes`) now defaults to 100,000
  instead of 8,000,000, and it measures the tool result, base64-encoded file included, rather than
  the file. A bundle that sets its own value keeps it, but because base64 now counts, the same
  value inlines files about a quarter smaller. Raise it only if every AI client your organization
  uses accepts larger results. See ADR 0092.
- **Local installs show every requester as "Undetected".** Every AI system on your computer uses
  the same credential, so PrivacyFence cannot tell them apart. Approval cards, the approvals list
  and the Audit Log page now say **Undetected** instead of a name the AI system gave itself with a
  **Not verified** badge, or "Unrecognised AI system". The audit log still records the name the AI
  system sent. Organization mode is unchanged.
- **Write tools are now advertised as writes.** AI clients used to be told that every PrivacyFence
  tool was read-only. Now reads are read-only, writes are writes, and the two tools that delete
  something (`calendar_delete_event` and `drive_sheets_delete_dimensions`) are marked destructive.
  PrivacyFence never tells an AI client anything false about a tool, and there is no setting that
  makes it. Your AI client may therefore ask for its own confirmation before a write, in front of
  PrivacyFence's approval. Claude Desktop and Claude Code both let you always allow a tool, so you
  can turn their prompt off for PrivacyFence's tools; PrivacyFence's approval card still decides.
  See ADR 0086 and ADR 0089.
- **The PrivacyFence meta-tools' descriptions are shorter.** The six longest `privacyfence_*`
  tool descriptions were condensed to at most 1024 characters each, so AI clients that reject a
  longer tool description accept them. What they tell the AI system to do is unchanged.
- **A denied request tells the AI system what to do next.** A plain Deny now reaches it as
  "Request denied by user. Don't retry the same call; ask the user how to proceed." instead of a
  bare "Request denied by user", so it stops retrying the same call blindly. A deny can also carry
  a reason chosen from a short list (stop, wrong target, change the content, try another way) and a
  short note of up to 500 characters; the AI system receives both, whether the deny reaches it
  directly or through `privacyfence_await_approval` (under a new `denial_feedback` key). The note
  goes only to the AI system that made the request: the audit log records the reason and the
  note's length, never its text. See ADR 0083 and ADR 0084.
- **A remembered denial says it is one.** When you deny a read (a Drive download, say), an
  identical request in the next few minutes, even from a new conversation, is denied without asking
  you again. The AI system is now told that: the message says the user was not asked again, how long
  ago you denied the identical request, and how long PrivacyFence remembers it, so it no longer looks
  like a failure. See ADR 0090.
- **The app now looks like the website.** The app and the website share one set of design files
  (colours, spacing, layout building blocks and the rules they follow; ADR 0078), so approvals,
  settings, connections and passkeys use the website's colours, rounded cards, buttons and header
  (which folds its links into a menu when the window is narrow), in light and in a dark mode based
  on the website's own dark panel (ADR 0079). Keyboard focus shows the website's clear focus ring
  instead of the browser's default outline. The approval card uses your system font instead of a
  serif, which also makes every card smaller. Allow once is still the one filled button, Deny
  still outlined, and Always allow still a small link. Writes, possible personal data and
  unverified requesters still each have their own label or icon, not only a colour.
- **Every page works on a phone.**
  - **Settings:** in a narrow window the section list becomes a row of tabs above the page (and
    Privacy Filter's services a second row), so each section gets the full width; every setting
    shows its label and description above its switch or choice. In a wide window the section
    list stays on the left, now as a card.
  - **Approvals, connections and passkeys:** every request on the approvals list is a card. The
    connections page shows each service's state as a label (Connected, Not connected, Not set up
    by your organization), and the Telegram sign-in brings up the phone keypad for your number
    and the number pad, with the code suggested, for the verification code.
  - **The approval card and its confirmation dialogs** fit the space they are shown in, not only
    the width of the screen: in a narrow browser window or a tablet the card's two columns stack
    instead of squeezing the preview. In a wide desktop window the card uses more of the width,
    so a PDF preview there has room for the browser's own viewer.
  - **The pages shown when an approval is no longer pending, is still being prepared, or you are
    not signed in** fit a phone screen instead of appearing zoomed out.
  - Every button, checkbox and option on these pages is large enough to tap, and nothing needs a
    mouse: a value cut short on the approval card (a long list of attendees, a long stated
    reason) opens in full when you tap or click it, and what "Not verified" means next to a
    requester is written under it rather than hidden in a tooltip.

### Removed

- **The option to advertise every tool as read-only**, which only the 5.0.0a1 pre-release had:
  `build_org_bundle.py --tool-annotations`, the `X-PrivacyFence-Tool-Annotations` request header,
  and the second Claude Desktop extension, `PrivacyFence-no-prompts.mcpb`. An organization bundle
  built with `--tool-annotations` now stops the daemon from starting, with a message naming the
  key, instead of quietly behaving differently than it says; rebuild it without the flag
  (`--merge` drops the key). If you installed "PrivacyFence (no Claude prompts)", remove it under
  Claude Desktop's **Settings → Extensions** and install `PrivacyFence.mcpb` instead. See ADR 0089.

### Fixed

- **A request still waiting for your approval no longer goes ahead before you decide.** When you
  took longer than the approval hold window (30 seconds by default), or another approval was
  already waiting, many actions ran anyway: a Drive download was handed to the AI system, or a
  calendar event, draft or other change was made, with only "approval pending" in the audit log.
  They now wait for your decision, and the AI system repeats the request once you approve. The audit
  log now shows that trail as one request: the pending row, the approved row and the row for the
  downloaded file share one request ID, and the file's row names the AI system that asked. An
  approval nobody came back for says what you decided and when, instead of reading like a card
  nobody answered. The Excel export gains Request ID and Expired Decision columns. See ADR 0093.
- **Claude clients are named correctly on approval cards and in the audit log.** In organization
  mode, claude.ai showed as Unrecognised AI system "Claude", and Claude Code as Unrecognised AI
  system "Claude Code (privacyfence)", until an administrator pinned them. They now show as
  "Says it is Claude" and "Says it is Claude Code" (whatever server name you gave
  `claude mcp add`); a pin is still what makes them verified. A registered name PrivacyFence
  doesn't recognise no longer hides a handshake name it does. Claude Desktop's extension is now
  recorded as Claude Desktop in the audit log.
- **`build_org_bundle.py` no longer ignores admin changes made without `--mode org`.** A command
  such as `--merge --idp-admin-group-value new@example.com` finished without an error but left the
  admin list as it was. It now stops and explains that changing the admin list means passing
  `--mode org` with every `--server-*` and `--idp-*` flag and the full list of admins. The
  organization setup guide now shows how to add or remove an admin.
- **The Claude Desktop extension no longer exits silently when started through a symlinked
  path.** If the folder the extension was installed in was reached through a symbolic link, the
  extension quit at once without connecting or logging anything, and Claude Desktop reported no
  PrivacyFence server. It now starts whichever path it is launched from.
- **Organization mode: Settings explains an outdated per-user settings file instead of showing
  "Internal server error".** A user's own settings file that still has the old
  `auto_accept_rules:` or `auto_accept_grants:` section made the Settings page fail with a bare
  error. An administrator now sees which file to fix and how; other users are told to ask an
  administrator. The file itself still has to be updated by hand, as the install-wide one does.
- **Organization mode: signing out from the connections page and connecting Telegram work again
  in a browser.** The page's security policy refused to send either form, so neither button did
  anything. Signing out now lands on a "You're signed out" page with a **Sign in** link, rather
  than going back through your identity provider's sign-in.
- **A PDF in an approval can now be read on a phone.** Phone browsers do not show a PDF inside
  a page (Android shows nothing, iPhone one page that cannot scroll), so the approval card now
  shows the document's first five pages as pictures, with a note such as "Showing pages 1–5 of
  12". If a PDF cannot be drawn, its text is shown instead. See ADR 0080.
- **Tables in an approval stay readable at any width.** A list of records with many columns, such
  as Salesforce search results, is shown one record at a time as label and value lines whenever
  the card has too little room for its columns — on a phone, and also on a desktop when the table
  has many columns — instead of squeezing every column until the words break apart.
- **A download link opened while signed out comes back to the download after you sign in.** It
  used to leave you on the approvals page with the link lost, which is the usual case when a link
  is tapped inside an AI app on a phone. You still have to sign in as the person the file was
  prepared for.
- **Connector icons in Settings no longer disappear** the first time the page updates on its own
  (a sign-in finishing, a rule changed elsewhere); they used to go blank until the page was
  reloaded.
- The **Review** button on the approvals list showed its text in almost the same colour as the
  button, several highlighted controls in settings were hard to read in dark mode, and Privacy
  Filter's Allow/Redact/Block choice now uses the same green, amber and red in dark mode as in
  light.

## [4.7.0] — 2026-09-26

### Added

- **New website pages explain PrivacyFence before you install it:** `/how-it-works/` (the request
  flow as a diagram, and one read and one write approved step by step), `/security/` (the security
  model in brief, ending with what PrivacyFence does not claim), `/enterprise/` (local mode and an
  organization deployment side by side, with prerequisites and limits) and `/connectors/` (what
  an AI client can read, what is reviewed and which writes need approval, per connector). The
  site's menu links them and the docs. The README is shorter and links the docs on the website.

- **A website page per connector, and an FAQ:** `/connectors/google-workspace/`, `/slack/`,
  `/salesforce/`, `/jira-confluence/` and `/telegram/` each say what an AI client can do there,
  what is reviewed and what needs approval, what the PII check scans in that service's content,
  and how to set it up. `/faq/` answers the questions people ask before installing: where data
  goes, which AI clients work, what the AI sees before approval, automating routine requests,
  certification, local or organization mode, cost, and verifying a download. The site's menu
  links the FAQ, and `/connectors/` links each connector's page.

- **The Slack, Salesforce, Jira and Confluence, and Telegram pages on the website now show an
  approval card** for a read in that service, with the PII check's findings, as the Google
  Workspace page already did. Each is generated from example data, never a real account.

- **A release history page, `privacyfence.eu/releases/`,** lists every published version on
  every channel (stable, release candidate, beta and alpha), newest first, each with its release
  date, its installers and their SHA-256 checksums, and a link to its release notes. It works
  without JavaScript. The download page's "All releases" link and the site footer point to it.
  The list comes from a new download-server endpoint, `GET /api/releases/history`, which returns
  release metadata only and never counts as a download.

### Security

- **An auto-accept rule for your own Slack DM matched every one-to-one DM.** `dm_with_myself` and
  `send_to_myself` checked only that the channel was a DM, so reads of, and messages to, a DM with
  anyone else went through without a card. They now match only your DM with yourself, as Slack
  reports it; a DM PrivacyFence cannot confirm as yours asks as before.

- **A Drive folder rule for moves checked only the folder a file was moved out of.**
  `move_within_approved_folders` auto-approved moving a file out of an approved folder to anywhere
  else. A move now auto-accepts only when both the current folder and the destination are in the
  rule, and an "Always allow" offered for a move names both folders.

- **One approved write could be performed twice.** When you approved a write while the AI client
  was still waiting for it, the same write sent again within five minutes went through without a
  new card, and two identical writes sent at the same moment both went through on one approval.
  Every approved write is now performed once: sending it again asks again, and a second identical
  write sent while the first is still waiting is refused with nothing written. The audit log also
  no longer records a released read, or a write approved while the client waited, as `expired`.
  See [ADR 0073](docs/adr/0073-an-approved-write-is-single-use-and-an-approved-read-replays.md).

- **Organization mode: approving several requests at once skipped step-up when no passkey was
  enrolled.** With step-up on, `require_passkey` off and no passkey, a batch approval went through
  without any check, although a single approval would have asked for an identity-provider sign-in.
  Such a batch is now refused with nothing applied; approve each request from its card, or add a
  passkey at `/security`. Denying several at once still needs no step-up.

### Changed

- **You can now add a passkey with a security key or your phone, not only one built into the
  computer.** The Security page used to ask the browser for a built-in authenticator only (Touch
  ID, Windows Hello), which most Linux desktops don't have, so with passkey step-up on by default
  a Linux user could be left unable to approve anything. The browser now also offers a USB or NFC
  security key, or your phone over its QR-code flow. Whatever you use still has to check your PIN,
  fingerprint or face. See [ADR 0055](docs/adr/0055-step-up-passkey-enrollment-accepts-any-authenticator.md).

- **The Windows installer now refuses anything but 64-bit x64 Windows.** It used to install on
  32-bit and arm64 Windows too, which are not supported: on Windows 11 on arm64 it ran under
  emulation, and elsewhere it installed in 32-bit mode, where the service could not start. See
  [ADR 0054](docs/adr/0054-the-windows-installer-refuses-anything-but-native-x64.md).

- **Messages no longer cite internal tracker and plan references.** Log lines, refusal and error
  messages, the Windows service description, the macOS installer's welcome screen, the Linux
  service's documentation link, the `.mcpb` shim's "daemon not running" message, and the `--help`
  text of `build_org_bundle.py`, `verify_audit_log.py` and the other scripts now say what they
  mean in words, or name the ADR that explains it. The daemon's insecure-storage warning now reads
  "Insecure storage permissions: …". See
  [ADR 0056](docs/adr/0056-code-carries-no-project-history.md).
- **The "Not authorized" page describes how sign-in works today instead of what changed.** It now
  reads "PrivacyFence never gives a sign-in link to the program it governs." and "The link is not
  written to any file either, where every program running as you could read it."
  `privacyfence_status`'s "not set up" message to the AI client likewise says PrivacyFence "never
  issues" it a sign-in link.

### Fixed

- Approval cards show a readable date in the Date column of Slack, Telegram and Jira tables, in
  one format for all three (`2026-09-16 18:02 UTC`). Slack showed its raw message ID
  (`1757926320.000100`) and Telegram a full timestamp with seconds and a UTC offset. The data
  returned to the AI system is unchanged: Slack still returns the raw `ts`, which it needs to
  address a message or thread.

- Detected PII is now highlighted in table previews too, not only in text. Slack and Telegram
  message lists, Salesforce records and report rows show their content only as a table, so the
  approver had to find the match by eye.

- In a two-column table on an approval card, such as a Salesforce record's Field/Value table, a
  long value no longer squeezes the field name until it breaks mid-word ("Descripti" / "on").

- **Search-engine crawlers no longer inflate the download count.** `downloads.privacyfence.eu`
  now serves a `robots.txt` that keeps crawlers off installer downloads, and every download link
  on the website is marked `nofollow`. Crawlers that ignore both are still counted, and counts
  from before this change may include crawler downloads.

- The `not_shared_drive` condition read Drive's "shared with someone" flag, so it rejected My
  Drive files you had shared and let files in a shared drive through. It now holds only for files
  that are not in a shared drive.

- Installing or updating an organization config bundle from Settings now takes effect straight
  away: connectors that were already running, and the tools they offer to AI clients, switch to
  the new bundle's settings without a restart.

- In organization mode, connecting Slack from the Connect page now requests the Slack scopes the
  administrator set in the bundle (`--slack-scopes`) instead of always requesting the defaults.

- `build_org_bundle.py` now gives the correct install steps for an organization-mode bundle (copy
  it to the server and restart; Settings has no install button in that mode). It also lists the
  step-up redirect URI (`/oauth/stepup/callback`) alongside the two sign-in URIs, prints each
  configured connector's `/oauth/callback/<service>` URI, and includes Apps Script in its Google
  options heading.

- Google connector credential errors (Gmail, Drive, Calendar, Contacts, Tasks) no longer tell you
  to re-run PrivacyFence with a command-line flag: `--oauth-setup` never existed, and the
  per-connector OAuth flags are refused on a packaged install. They now tell you to authenticate
  or reconnect the connector from Settings (Connectors), or from `/connect` in org mode.

- On macOS, the message after `uninstall` no longer tells you to re-run a script the uninstall
  just deleted. It now says to install PrivacyFence again, then run `uninstall --purge`.

- On macOS, privilege-separation errors now give the full
  `sudo /Applications/PrivacyFenceApp.app/Contents/Resources/scripts/macos_privilege_separation.sh …`
  command, not a path that only works inside a source checkout.

- The Windows `status` check and the install audit now say what an unreadable handoff directory
  actually breaks: the companion app and the MCP extension cannot find the daemon. The old wording
  blamed the MCP token.

- `scripts/verify_audit_log.py`'s examples now name the real audit log directory
  (`<data>/authority/logs/audit`) and show the separated-install paths with `sudo`.

- The nginx configuration in the organization deployment guide now works on the nginx 1.24 that
  Ubuntu 24.04 ships: it enables HTTP/2 with `listen 443 ssl http2` instead of an `http2 on;` line
  that nginx 1.24 rejects.

### Removed

- The seeded `settings.yaml` no longer contains `policy.engine: v1`, a setting nothing has read
  since the old rule evaluator was removed. An existing copy of the key is still ignored and can
  be deleted.

## [4.6.1] — 2026-09-25

### Added

- **The documentation is on the website,** at `privacyfence.eu/docs/`, with navigation, search
  and a layout for phones. It shows the docs of the latest stable release and says which version
  that is; contributor docs and design records stay on GitHub. The download page lists the
  current release's installers even without JavaScript, and the site offers `llms.txt` and
  `llms-full.txt` for AI assistants.

### Fixed

- **The companion no longer says a separated install "is not privilege-separated".** Whenever
  the daemon wrote a file directly into its data directory (`/Library/Application
  Support/PrivacyFence` on macOS, `/var/lib/privacyfence` on Linux), it also tightened that
  directory from `0711` to `0700`. Your own account could then no longer look inside, so the
  menu-bar companion took the install for an unseparated one and refused **Start**, **Restart**
  and **Stop**. The directory now keeps the mode the installer gave it. If it is already wrong,
  the next write puts it back. On an install that really has no background service yet, those
  items now show the command that finishes setting it up instead of a dead end.

## [4.6.0] — 2026-09-25

### Added

- **privacyfence.eu has a privacy policy and an imprint** (`/privacy/`, `/imprint/`), linked from
  every page's footer together with the contact address, `info@privacyfence.eu`.

- **The website uses Google Analytics, only if you accept it.** A banner asks first, with
  *Accept* and *Decline* side by side. Until you accept, nothing is sent to Google and no cookie
  is set; *Cookie settings* in the footer changes the answer at any time. Download counts are
  still made without cookies, whatever you choose.

### Changed

- **The website works on phones:** below tablet width the header links are in a menu instead of
  hidden, and links and buttons are large enough to tap. Pages now carry search and social-card
  metadata, and `robots.txt` and `sitemap.xml` welcome every crawler, AI crawlers included.

- **New product description** on the homepage and in the README: an open-source privacy and
  approval gateway between AI assistants and your business systems.

- **The user documentation is rewritten against the current code.** Installation is split into a
  short `docs/getting-started.md` and one page per platform (`install-macos.md`,
  `install-windows.md`, `install-linux.md`). New pages cover how PrivacyFence works
  (`how-it-works.md`), approvals and policy (`approvals-and-policy.md`), every connector tool and
  its gate (`tools-reference.md`, generated from the code), every configuration key
  (`configuration-reference.md`) and the connect flow shared by all services
  (`connecting-a-service.md`). The three organization-mode docs are one guide,
  `org-mode-setup-guide.md`. `docs/TECHNICAL_REFERENCE.md`, `migration-guide.md`,
  `approval-list-ui-ux.md`, `approval-window-content-reference.md`, `file-type-support.md`,
  `claude-knowledge-boundary.md`, `org-mode-operational-readiness.md` and
  `org-mode-download-delivery.md` are removed; their content is in the pages above. The approval
  screenshots show the current approval list.

### Security

- **An organization server trusts `X-Forwarded-For`/`X-Forwarded-Proto` only from the addresses
  given with `--server-trusted-proxy`.** Before, its web server also trusted them from
  `127.0.0.1` and `::1` (or from `$FORWARDED_ALLOW_IPS`) by default, so any local process could
  change the scheme and client address a request appeared to have. A reverse proxy on the same
  host now has to be listed, as `--server-trusted-proxy 127.0.0.1`, which the setup guide's
  example already does.

- **Reading a Drive document shows and PII-checks everything the AI system receives.** The
  approval card and the PII check used to see only the first 2,000 characters, while approving
  released up to 100 KB of text, so an IBAN or ID number further into a document raised no
  warning.

- **Organization mode forwards each person's audit entries too.** With audit forwarding enabled,
  only the install's own log reached syslog or the HTTPS endpoint. The approve and deny decisions
  in each person's log were never sent, and they carried no `deployment_id`. They now reach the
  same destination with the install's `deployment_id`.

## [4.5.0] — 2026-09-25

### Added

- **Apps Script can be connected from Settings**, like the other Google connectors: *Connectors →
  Apps Script → Authenticate…* on a desktop install, and a *Connect* button on an organization
  server's `/connect` page. Before, the only way to authorize it was running the app with
  `--apps-script-oauth`, and its "re-authorize" errors now point at Settings instead. An
  organization server's Google connector client needs
  `https://<your-server>/oauth/callback/apps_script` added to its registered redirect URIs.

- **`--agent-links` / `--no-agent-links` for `scripts/build_org_bundle.py`**, writing the org
  bundle's `download_delivery.agent_links` (on by default, unchanged) instead of requiring the
  bundle to be edited by hand.

### Changed

- **Linux: the `.deb` declares `amd64` only.** Its package metadata listed `arm64` too, but no
  arm64 `.deb` has ever been built or tested; `scripts/build_deb.sh` now refuses to package on a
  host architecture the package doesn't declare (#679, ADR 0044).

- **Linux: `apt remove` keeps your data, `apt purge` deletes it.** Removing the `.deb` now stops
  PrivacyFence and leaves its config, credentials and audit log in `/var/lib/privacyfence`, so a
  reinstall picks them up; it no longer moves them into your home directory. `apt purge` deletes
  that directory and the `privacyfence` service account and group.
  `privacyfence-privilege-separation disable` is replaced by `uninstall` (same keep-the-data
  behavior) and `uninstall --purge`. See ADR 0042.

- **An organization server's Approvals page now updates live**, the way the desktop app's always
  has: a new approval, or one decided from another tab or device, appears or disappears without a
  manual reload, and the header's live indicator shows whether the page is connected. Each person
  still sees only their own queue.

- **Org bundles bind the daemon to loopback by default.** `scripts/build_org_bundle.py
  --server-bind-host` now defaults to `127.0.0.1` instead of `0.0.0.0`, so a bundle built without
  the flag is reachable only by a reverse proxy on the same host, as the org-mode setup guide
  already required. A bundle with no `server.bind_host` also binds `127.0.0.1` (was `localhost`).
  Pass `--server-bind-host` explicitly when the proxy runs on another host.

- **Uninstalling on macOS keeps your data unless you ask for it to be deleted.** `sudo
  /Applications/PrivacyFenceApp.app/Contents/Resources/scripts/macos_privilege_separation.sh
  uninstall` replaces `disable`: it stops PrivacyFence, removes its LaunchDaemon, companion
  LaunchAgent, staged copy under `/Library/PrivacyFence` and the app the `.pkg` installed, and
  leaves the data under `/Library/Application Support/PrivacyFence` and the `_privacyfence`
  account in place, so installing again picks everything up. `uninstall --purge` also deletes the
  data and the account. `disable` moved the data back into `~/.privacyfence`; nothing does that
  now. See [ADR 0042](docs/adr/0042-uninstall-replaces-disable.md).

- **Uninstalling on Windows keeps your data unless you ask for it to be deleted.** The uninstaller
  now runs `privilege-separation.ps1 uninstall`, which replaces `disable`: it stops and removes the
  `PrivacyFence` service and the companion's sign-in task and leaves `%ProgramData%\PrivacyFence`
  and the `PrivacyFenceUsers` group in place, so installing again picks everything up. Tick the
  uninstaller's new **Delete PrivacyFence data** checkbox (unchecked by default) to delete them
  too, which runs `uninstall -Purge`; a silent uninstall never deletes data. `disable` moved the
  data back into `%LOCALAPPDATA%`; nothing does that now. See [ADR 0042](docs/adr/0042-uninstall-replaces-disable.md).

- The installers now refuse a system older than PrivacyFence supports instead of installing an
  app that cannot start: the macOS `.pkg` requires macOS 13 on Apple silicon (an Intel Mac is
  refused), the Windows installer Windows 10 / Windows Server 2016, and the `.deb` declares its
  glibc and systemd floors as package dependencies (glibc 2.38, systemd 242: Ubuntu 24.04 or
  Debian 13 and newer). The support matrix in `docs/platform-support.md` now lists each
  platform's minimum.

### Removed

- **Linux: the `.deb`'s daemon autostart entry and the separation tool's migration steps.** The
  package no longer ships `/etc/xdg/autostart/privacyfence.desktop` (the daemon is a system unit),
  and `privacyfence-privilege-separation enable` no longer moves `~/.privacyfence` into
  `/var/lib/privacyfence` or disables a pip install's `--user` unit (ADR 0041).

- **The v1 auto-accept settings format is no longer read or converted.** An install upgrading
  from 4.1–4.4 needs no change: those versions already converted your rules to the `auto_accept:`
  section and left the old `auto_accept_rules:`/`auto_accept_grants:` sections behind, and 4.5
  removes those leftovers on its first start and logs a warning naming what it removed. A
  `settings.yaml` whose v1 sections were never converted (one edited by hand, or last started
  before 4.1) now stops PrivacyFence at startup with a configuration error naming the section,
  instead of being converted. Remove the section and recreate its rules on the Settings
  Auto-accept page. The one-time conversion, its `settings.yaml.bak` backup and the "your
  auto-accept rules were migrated" Settings notice are gone, and a fresh install's default
  `settings.yaml` is written in the current format. See
  [ADR 0041](docs/adr/0041-only-the-current-install-layout-is-supported.md) and
  [ADR 0047](docs/adr/0047-settings-an-earlier-release-converted-are-cleaned-up-not-refused.md).

- **Org mode: the old registered-clients format is no longer read.** An entry in
  `oauth_clients.json` that uses the format from before registered clients recorded their last use
  is now skipped, with a warning in the log, and that client has to register again. Entries in the
  current format still load. See
  [ADR 0041](docs/adr/0041-only-the-current-install-layout-is-supported.md).

- **Files from earlier data-directory layouts are no longer moved or deleted at startup.** The
  daemon no longer moves a `config/settings.yaml`, `webauthn_credentials.json`, `web_token`,
  `web_token_version` or `logs/audit/` it finds directly under the data directory into
  `authority/`, no longer deletes a leftover shared `handoff/mcp_token` on a privilege-separated
  install, and no longer deletes old `approvals_url`/`settings_url`/`security_url` files. See
  [ADR 0041](docs/adr/0041-only-the-current-install-layout-is-supported.md).

- **The Claude Desktop extension gets its MCP token only from the running PrivacyFence.** It no
  longer falls back to reading an `mcp_token` file when it cannot get a token over PrivacyFence's
  control channel. Instead it stops with an error asking you to check that PrivacyFence and the
  extension are the same version. On Windows it also no longer looks for PrivacyFence under
  `%LOCALAPPDATA%\Programs`, where no current installer puts it.

- **The macOS installer no longer moves data from an earlier layout.** `enable` (and so the `.pkg`)
  no longer moves `~/.privacyfence` into `/Library/Application Support/PrivacyFence`, no longer
  moves files into `handoff/` from the root of the data directory, and no longer disables a
  per-user `com.privacyfence.app` LaunchAgent. See
  [ADR 0041](docs/adr/0041-only-the-current-install-layout-is-supported.md).

- **The Windows installer no longer registers a daemon sign-in task or moves data from an earlier
  layout.** The daemon is a Windows service, and the companion's `PrivacyFenceCompanion` task is
  now the only Scheduled Task an install has (the `PrivacyFence` task the installer used to
  register and then disable is gone, and `privilege-separation.ps1 status` no longer reports
  `STILL AUTOSTARTS`). `enable` no longer moves an existing `%LOCALAPPDATA%\PrivacyFence` into
  `%ProgramData%\PrivacyFence`. See
  [ADR 0041](docs/adr/0041-only-the-current-install-layout-is-supported.md).

### Fixed

- **"Could not add a passkey: The operation either timed out or was not allowed" now says why.**
  That is the browser's own wording for two different problems -- the prompt was cancelled or
  timed out, or the device has no built-in authenticator ready (on Windows: Windows Hello has no
  PIN or fingerprint set up). The Security page now tells them apart and says what to do: set up
  Windows Hello under *Settings → Accounts → Sign-in options*, or retry and finish the prompt,
  which can open behind the browser window. Adding a passkey a device already has enrolled says
  so too, instead of the raw `InvalidStateError`.

- **Windows: a service that refuses to start now says why in the event log.** A configuration
  error found at startup used to go to a console the service doesn't have, before the daemon had
  opened its own log file, so the service stopped within seconds and nothing said why. The reason
  is now part of the "PrivacyFence exited with status 1" entry in the Application event log.

- **Windows: PrivacyFence's event log entries show their text.** The installer never registered
  PrivacyFence as an event log source, so Event Viewer showed every PrivacyFence entry with an
  empty message, and `Get-WinEvent -FilterHashtable @{ProviderName='PrivacyFence'}` failed with
  "The parameter is incorrect". The installer now registers the source, and uninstalling removes
  it.

- **Salesforce stays signed in past its first token refresh.** With refresh token rotation on
  (an option on Salesforce's External Client Apps), each refresh returns a new refresh token and
  spends the old one; PrivacyFence kept the old one, so the connector worked for a few hours after
  signing in and then failed with "Session expired or invalid" until you signed in again. A failed
  refresh now also logs Salesforce's reason (e.g. `invalid_grant: expired access/refresh token`).

- **Authenticate… for a Google connector opens the sign-in tab again.** On a desktop install,
  clicking *Authenticate…* for Gmail, Drive, Calendar, Contacts, Tasks or Apps Script only wrote
  the Google sign-in link to the log: PrivacyFence runs in the background without access to your
  desktop, so it couldn't open a browser itself. Google sign-in now asks PrivacyFence's
  menu-bar/tray app to open the tab, as Slack, Salesforce and Jira/Confluence already did. A
  sign-in not finished within three minutes now fails with an error you can retry, instead of
  leaving the connector stuck as busy.

- **Windows: an upgrade no longer stops at "Setup was unable to automatically close all
  applications".** The installer already ended PrivacyFence's service and processes before copying
  files; it now also waits until they are actually gone, and anything still holding a file is
  closed rather than only asked to close — PrivacyFence's background processes have no window to
  answer that request, so it always failed, and a silent install aborted there. See ADR 0045.

- **The Claude Desktop extension keeps trying for up to 30 seconds when PrivacyFence doesn't
  answer its first token request.** When Claude starts, the extension asks the running
  PrivacyFence for its MCP token. If PrivacyFence was busy with another request for more than
  five seconds, for example while its menu-bar app was starting at login, or was restarting
  during an upgrade, the extension gave up at once, and Claude showed the PrivacyFence server as
  failed until it was restarted. It now retries every second for up to 30 seconds. If
  PrivacyFence refuses the request, or your account isn't allowed to connect to it, the extension
  still stops at once.

- **Adding a second OS account no longer changes who owns an install.** On macOS, Windows and
  Linux, `enable --for-user <name>` for another account (ADR 0008) rewrote the install's recorded
  owner with that account's name. PrivacyFence gives the recorded owner the install's original
  data — connected accounts, policy and audit log — so after the change the added account was
  served that data and the original owner got a new, empty identity. Every platform's
  separation script now keeps an owner that is already recorded and records one only when the
  install has none yet; a macOS or Windows re-run with nobody signed in also no longer clears it
  (ADR 0043). An install that was already affected is not changed back automatically; the
  separation script's `status` shows which account is recorded as the owner.

- **Telegram works on a PyPI install.** The sdist and wheel now carry PrivacyFence's Telegram app
  credentials, as the macOS, Windows and Linux installers already did, so `pip install
  privacyfence` no longer needs your own `api_id`/`api_hash` to connect Telegram (ADR 0040).

- **An organization server's Settings → Auto-accept page shows resource names, not IDs.** A rule
  naming a Drive folder, task list, Slack channel, Jira project or other resource now reads by that
  resource's name, as it already did on a desktop install, looked up through the signed-in user's
  own connected accounts. Before, it showed the raw ID.

- **The org-mode setup guide now explains how to name admins when Google is the sign-in
  provider.** Google's sign-in tokens carry no groups, so the guide's `groups` example left every
  user, Workspace admins included, without the admin-only Settings pages (Privacy Filter, AI
  systems). It now shows naming admins by email address (`--idp-admin-group-claim email`).

### Security

- **Recovery-code sign-in is audited, rate-limited and needs a human session.** `POST
  /security/recover` now records every refused attempt in the audit log
  (`webauthn_recovery_refused`, with the reason and never the code), not just a successful one. On a
  privilege-separated install it refuses a session that was not opened from the companion, the same
  as approving a decision does. Attempts are limited to 5 per session and 20 across all sessions in
  any 15 minutes; the next one gets a `429` with `Retry-After`.

## [4.4.0] — 2026-09-24

### Added

- **Gmail drafts can carry your Gmail signature** (#643). The six draft tools take an
  `include_signature` argument, defaulting to a new *Append Gmail signature to drafts* setting
  (Settings → Privacy Filter → Gmail; `gmail.append_signature_to_drafts` in `settings.yaml`, off by
  default). The signature is the one Gmail stores for the sending address, appended as HTML to
  rich-text drafts and as plain text (after a `-- ` line) to plain ones, and it is shown in the
  approval popup with the rest of the draft. A new `send_as` argument sends from one of the
  account's Gmail send-as addresses instead of the default, using that address's signature; an
  address that isn't one of them is refused before any popup. Gmail's separate "new email" and
  "reply" signature choices aren't available through its API, and a signature image uploaded into
  Gmail itself (rather than linked) may not display. The user's own signature doesn't trigger the
  popup's "possible personal data" note (ADR 0038).

- **The audit log and its weekly Excel export gain four columns for which AI system made each
  request** — `agent_id`, `agent_name`, `agent_version` and `agent_source` (audit schema 5,
  ADR 0006 / ADR 0035). Nothing fills them yet, so every new entry records them empty, which
  reads as *unknown*; older entries load with them empty too, and a log mixing old and new
  entries still verifies. The Excel source column is labelled so a claimed identity reads as a
  claim: only `override` and `oauth_client` are verified.
- **Every connector tool call now records which AI system says it made it** — the `clientInfo`
  name and version from the MCP handshake (or, on a session-less 2026-07-28 request, from that
  request itself), and in org mode the name the client registered with, falling back to the
  handshake. All of these are the client's own claim, so they are recorded as `client_info` and
  never change what is allowed: the same call gets the same decision, rule match and released
  data whatever name the client gives. Names are sanitized and length-capped; a client that gives
  none is recorded as unknown. PrivacyFence's own `privacyfence_*` tools are not attributed.
- **The approval card and the approval list now show which AI system is asking, and how sure
  PrivacyFence is of it** (ADR 0006 decision 4). A verified identity shows the product's own logo,
  its name and a *Verified* badge. A name the AI system gave for itself shows no logo, reads
  "Says it is ChatGPT" and is marked *Not verified*; the card's own wording then says "the AI
  system" rather than repeating the claimed name. A client that gives no name, or a name
  PrivacyFence does not recognise, shows "Unrecognised AI system" with the name it sent. The card
  no longer says "Claude" unless the request was identified as Claude. Logos are bundled with
  the app, never downloaded, and never taken from what the client sends. Today every identity is
  one the client gave for itself, so every card shows the *Not verified* form until verified
  identities arrive.
- **An administrator can now verify which AI system an OAuth client is** (ADR 0006, ADR 0035
  decision 3). In organization mode, a new admin-only *AI systems* settings page lists every OAuth
  client registered with the server and pins one to the AI system it really is. Pinning and
  unpinning need a passkey when step-up is on, and every change is recorded in the audit log. Only
  a pinned client is shown and recorded as verified; the name a client registered with never
  overrides a pin, and a pin never moves to another registration. In local mode, a new optional
  `settings.yaml` section, `agent_overrides:`, maps the name an AI system gives to the one it is.
  It only relabels the name: the request is still marked *Not verified* on every install,
  privilege-separated or not, because the mapping is chosen by the name the AI system sends and
  every AI system on the machine shares the same local credential (ADR 0037).
- **The Audit Log settings page shows which AI system made each request, and how sure
  PrivacyFence is of it**, in both modes. In organization mode every user now sees the page, with
  their own recent decisions.

### Fixed

- **The Claude Desktop extension no longer fails to connect when PrivacyFence is slow to answer
  for a moment.** On a separated install, the extension asks the running PrivacyFence for its own
  MCP token when it starts, and gave up after one second. If PrivacyFence was busy with another
  request at that moment, the extension fell back to a shared token file that a separated install
  no longer has, and exited: Claude Desktop showed the PrivacyFence server as failed until it was
  restarted. It now waits up to five seconds, the same as PrivacyFence's own command-line tools.
- **macOS: `macos_privilege_separation.sh enable` no longer aborts with "kept starting as 'root'"
  on a correctly configured install.** It checked which account the daemon was running as the
  moment launchd reported a process ID, which can be before launchd has switched that process
  from `root` to the `_privacyfence` service account. It then stopped a daemon that was starting
  correctly, retried, and gave up after three attempts. It now waits for that switch to finish
  before checking.

## [4.3.0] — 2026-09-24

### Added

- **Local mode's settings dispatcher now records every settings change — and every step-up
  refusal of one — in the audit log**, the same way org mode's settings routes already do. Before
  this, a local install's own `POST /api/settings/{action}` dispatcher never called
  `_record_settings_audit` at all, so nothing about a local settings change (a policy tweak, a
  new auto-accept rule, a connector being enabled) showed up in that install's own audit log.

### Changed

- **Org mode's settings pages (`/settings`, `/settings/privacy`) now render through the same
  capability-filtered `settings_window_html.build_html()` local mode's own settings page uses**,
  instead of a separate, plain-HTML-forms renderer (`web/org_settings_pages.py`, deleted). Org
  principals get the same nav/section layout local mode does, filtered to what actually applies:
  Auto-accept for every signed-in principal; General (its PII Detection Gate card only) and
  Privacy Filter for an admin only; Connectors and Audit Log, which have no org-mode equivalent,
  are hidden entirely. This also closes a gap PSC-4a/PSC-4b both flagged and left open: org mode's
  settings pages now carry the same WebAuthn step-up ceremony UI (a passkey prompt) local mode's
  own settings page does, instead of a step-up refusal showing raw JSON.
- Org mode's four bespoke settings-write routes (`/api/settings/rules/add`, `/api/settings/rules/
  remove`, `/api/settings/privacy/policy`, `/api/settings/privacy/pii`) are now one generic `POST
  /api/settings/{action}` — the same path and JSON body shape local mode's own settings dispatcher
  already answers, restricted to the six actions `org_settings_scope.ACTION_SCOPES` permits for org
  mode. `add_policy_rule` now accepts more than one verb in a single submission, matching the
  shared page's own "Add a rule" form.
- **Opening PrivacyFence itself now opens Approvals, on every platform.** On macOS, a
  double-click on PrivacyFence in `/Applications` used to do nothing visible: it started a second
  daemon as you, which a separated install refuses. It now runs a launcher that opens Approvals
  through the companion. If the menu-bar icon isn't running, the launcher starts it first. The
  daemon keeps running in the background exactly as before. On Windows, the main Start Menu
  **PrivacyFence** entry now does the same thing instead of opening the bare settings URL, which
  only worked if the browser was already signed in. When the companion is already running, the
  click asks you to confirm before opening. ([ADR
  0031](docs/adr/0031-clicking-privacyfence-opens-approvals-through-the-companion.md))

### Removed

- **The deprecated v1-shaped auto-accept meta-tools**, `privacyfence_list_auto_accept_rules` and
  `privacyfence_propose_auto_accept_rule_change`. They were kept as working aliases for one minor
  release (ADR 0004 decision 3) after the policy v2 redesign; that grace period was honoured by
  4.1.2, the first stable 4.1.x. Use `privacyfence_list_policy` and
  `privacyfence_propose_policy_change` instead.

### Fixed

- **The Linux Applications-menu entry (and its Settings action) can approve again on a separated
  install.** The companion's channel refused every caller except the daemon's service account. So
  the menu click's request to the running `--serve` companion never got through, and it fell back
  to a link that could view Approvals but not approve anything. The companion's own user may now
  ask it to open Approvals or Settings, with the same confirmation dialog as before. Every other
  request on that channel is still restricted to the daemon.
- **macOS: the companion's menu-bar icon no longer vanishes a few seconds after it appears.** The
  status poll added in 4.2.1 redrew the icon and menu from a background thread, and AppKit kills a
  process (`trace trap`) that changes its menu bar off the main thread. Redraws are now queued onto
  the main thread.
- **macOS: `macos_privilege_separation.sh enable` no longer aborts half-way when
  `~/.privacyfence` contains a leftover socket** (`ditto: ... Operation not supported on socket`).
  Stale sockets are dropped before the merge, so the layout and launchd jobs are installed as
  normal.
- **macOS: `macos_privilege_separation.sh status` no longer reports a correct `handoff`
  directory as `WRONG MODE ... 770, expected 3770`.** The check ignored the setgid/sticky digit.

### Security

- **Org mode's own sensitive settings actions — adding or removing an auto-accept rule, and
  editing the install-wide privacy/PII policy — now go through the same passkey step-up gate
  local mode's dispatcher has enforced since #426 Phase 3.** Before this, `routes_org_settings.
  build_routes` took no `step_up` at all, so a step-up-requiring install still let any signed-in
  principal add an always-allow rule, and any admin flip the install-wide privacy/PII policy, with
  no fresh WebAuthn assertion — exactly the "what gets gated" bypass `_SENSITIVE_ACTIONS` exists to
  close, just left open on the org-mode side of the same dispatcher.

## [4.2.1] — 2026-09-23

*Supersedes 4.2.0, which was tagged but never published. Its release build's `build` (macOS) and
`build-deb` jobs both failed the same packaged-artifact smoke-test assertion — "attested control
channel mint failed: 'ERROR that mint was not confirmed by the companion'" — because the smoke-test
helpers still minted their stand-in bootstrap code as root, and this same cycle's ADR 0008 change
(per-peer `principal_id` resolved from the real connecting uid) resolves root to its own `os-0`
principal rather than the install's owner, so the daemon's mint call reached an address nothing was
listening on. A false positive in the test harness, not a defect in the built `.pkg`/`.deb`/DMG;
`finalize-release` never ran, so no GitHub Release or PyPI/TestPyPI publish happened. Both smoke-test
helpers now connect as the install's owner instead of root, matching how a real companion connects.
Everything 4.2.0 would have carried is folded in below: from the outside this is a single
4.1.5 → 4.2.1 change.*

### Added

- The companion app (the menu-bar/tray icon on macOS and Windows; Applications-menu entries on
  Linux) now shows the local-mode daemon's own run state — a live status line
  (running/starting/stopped/failed/not responding) polled every few seconds — and can Start,
  Restart or Stop it directly, each with a real, platform-native administrator prompt (no standing
  grant). See
  [ADR 0026](docs/adr/0026-the-companion-manages-the-daemon-through-the-service-manager.md).
- `privacyfence-app --print-mcp-token`: prints this OS account's own MCP bearer token (minting one
  on first use), for a direct HTTP MCP client with no PrivacyFence extension of its own — see
  [ADR 0008](docs/adr/0008-one-principal-per-os-user.md).
- A new `privacyfence_create_upload_slot` tool lets a client with no `.mcpb` extension — Claude
  Code, org mode, or any other direct HTTP MCP client — upload a local file: it returns a URL to
  `PUT` the file's bytes to directly (no `Authorization` header needed), and the `upload_id` it
  hands back can then be passed to `drive_upload_file`'s new `upload_id` parameter or as an
  `"upload:<upload_id>"` entry in the `gmail_*_with_attachments` tools' `attachments` array. Org
  mode's own staged downloads (`drive_download_file`/`gmail_download_attachment`/
  `confluence_download_attachment`, once too large to return inline) now use the same kind of
  capability link by default instead of a cookie-authenticated one meant for a human's browser —
  configurable via `org_config.json`'s new `download_delivery.agent_links`. See
  [ADR 0028](docs/adr/0028-clients-without-the-shim-get-capability-urls.md).

### Fixed

- macOS: enabling privilege separation (the `.pkg` installer, or
  `macos_privilege_separation.sh enable`) no longer occasionally leaves the companion app not
  running until the next login. Restarting the companion in an already-logged-in session now waits
  for the previous instance to unload and retries through launchd's bootout/bootstrap race, the
  same way the daemon's own restart already did.
- `scripts/qa_authenticate_connectors.py --org-config <path>` no longer crashes with
  `shutil.SameFileError` when `<path>` already resolves to `org/org_config.json` (e.g. re-running
  the command with the default install location) — it now recognizes the bundle is already
  installed and skips the backup-and-copy instead of trying to copy the file onto itself.
- `daemon_main.py` (and anything invoking it, e.g. `scripts/qa_authenticate_connectors.py`) no
  longer crashes with an unhandled `PermissionError` on a machine that has #428 Phase 4 privilege
  separation enabled system-wide, even when the invocation passes its own explicit `--config` and
  never needed the (unusable) system-root default in the first place. `paths.py`'s legacy-file
  migration now logs and continues on a permission error from the destination's own `.exists()`
  check, the same as it already did for a failed `rename`.
- The Slack/Salesforce/Atlassian browser sign-in flow (`oauth_loopback.py`'s `run_browser_oauth()`,
  used by their `--*-oauth` CLI flags and the local-mode settings UI) no longer aborts outright on
  a host that can't auto-launch a browser (e.g. a headless SSH session with no `DISPLAY`) — it now
  always prints the authorize URL up front and keeps its local callback listener running and
  waiting, the same as when a browser does open, so a person can still complete sign-in by visiting
  that URL manually (typically through an SSH tunnel or SOCKS proxy). Previously it raised and tore
  the listener down in the same breath as telling the person to "visit manually," which made that
  instruction impossible to follow; Google's connectors (via `google-auth-oauthlib`) already
  behaved this way and were unaffected.
- A privilege-separated macOS install's daemon could be left unloaded after a `.pkg` upgrade, with
  no visible symptom (a `launchctl bootstrap`/`bootout` race). `enable` and the installer's own
  `postinstall` script now retry the bootstrap with backoff and verify the daemon actually came up
  before reporting success; the companion's new Start button (above) is the recovery path when it
  still doesn't.
- The Windows installer now stops the running `PrivacyFence` service and companion before copying
  files on an upgrade, instead of leaving files it may still have open locked against overwrite.
- Downloads and uploads (Drive, Gmail attachments, Confluence attachments) work again from Claude
  Desktop on a privilege-separated local-mode install: a new local file bridge routes local file
  access through the `.mcpb` shim instead of the daemon's own (inaccessible) filesystem view. The
  `.mcpb` extension must be reinstalled/updated in Claude Desktop for this to take effect — see
  [ADR 0007](docs/adr/0007-local-file-bridge.md).
- Connector errors about a local path (a missing file, an unwritable destination) now reach Claude
  directly instead of a generic "Tool call failed" message.
- A failed tool call is no longer replayed from the dedupe cache for the rest of its 30-second
  window; a call that staged a file-bridge download is never replayed either, since its download
  token is single-use.
- `drive_upload_file`'s approval preview no longer shows a file as 0 bytes when the daemon
  couldn't actually read it — the file is now read (or its absence reported) before the human is
  asked to approve anything.
- `drive_download_file`'s pre-approval PII scan no longer throws (and skips scanning) on a PDF
  over 100KB; files up to 5MB are now scanned from their full content instead of a truncated
  prefix pypdf can't parse.

### Security

- The bespoke-settings-route classification guard (`routes_settings.build_routes()` — every
  non-dispatcher POST route must be listed as sensitive or explicitly exempt, see
  [ADR 0014](docs/adr/0014-every-bespoke-route-is-classified-or-the-app-refuses-to-start.md)) is
  now an explicit `raise RuntimeError(...)` instead of a plain `assert`. Python strips `assert`
  under `python -O`/`PYTHONOPTIMIZE`, which would have let a daemon started that way mount an
  unclassified route without the `_SENSITIVE_ACTIONS`-shaped gating the guard exists to enforce;
  nothing shipped today is known to run with `-O`, but nothing prevented it either.
- **A second OS user added to a privilege-separated install's service group now gets their own
  isolated PrivacyFence identity, not the owner's.** Before this, every `/mcp` caller on such a
  machine — any account's Claude Desktop, Claude Code, or other MCP client — resolved to the same
  single principal and could reach the owner's Gmail/Drive/Slack access, policy, audit log and
  approvals. The daemon now learns which OS account is calling from the kernel's own peer
  credentials on the local control channel (`SO_PEERCRED`/`LOCAL_PEERCRED`/the named-pipe client's
  token) and mints each account its own MCP token (`MINT MCP`/`ROTATE MCP`, replacing the one
  shared `mcp_token` file, which is now removed on a separated install's startup), its own
  `/approvals` and `/security` (passkey/recovery), and its own per-user companion-channel address
  (`companion-<uid>.sock`, replacing the single machine-wide `companion.sock`). A new account
  starts with the packaged default policy and no connectors configured — connecting their own
  services, and a personal `/settings` page, are follow-up work, not part of this fix. This
  supersedes the interim guard from the previous release (which only refused a non-owner account
  outright); `enable --for-user` for a second account is unconditional again. See
  [ADR 0008](docs/adr/0008-one-principal-per-os-user.md).

## [4.1.5] — 2026-09-21

*Supersedes 4.1.4 and 4.1.3, neither of which was ever published. 4.1.3's release build stopped
before any artifact reached a GitHub Release or PyPI; 4.1.4's `build` job then failed at its own
`test_pkg_payload_is_not_relocatable` packaged-artifact smoke test — a false positive from a
`pkgbuild` behavior change on the runner image, not a real defect in the built `.pkg` — which
blocked that macOS artifact's own upload and, through `publish-pypi.yml`'s `wait_for_build` gate,
the sdist/wheel publish too. Neither tag ever reached anyone. Everything both versions would have
carried is folded in below: from the outside this is a single 4.1.2 → 4.1.5 change.*

### Fixed

- **Windows: a PrivacyFence that starts at sign-in on an install that isn't privilege-separated yet
  can now actually separate it.** The daemon repairs such an install by elevating the
  privilege-separation script through UAC, and that script *moves* the daemon's data directory from
  `%LOCALAPPDATA%\PrivacyFence` to `%ProgramData%\PrivacyFence`. But the daemon asking for the
  repair still had its own `logs\privacyfence.log` open inside that directory for the whole
  elevated run, and Windows refuses to move a directory holding an open file -- so the move failed
  with "The process cannot access the file because it is being used by another process", the whole
  `enable` rolled back, and PrivacyFence then refused to start at all ("Refusing to start: no /mcp,
  no approvals") every single time. The daemon now releases its log file for the duration of the
  elevated run, and `enable` also ends a companion left over from an earlier run before moving
  anything, since that holds the same directory open just as effectively.
- **A PrivacyFence that separates your install at startup now hands over to the service instead of
  carrying on as a second daemon.** Once the repair above succeeds, the daemon belongs to the new
  service account -- but the process that triggered the repair kept running, as you, against a
  data directory whose authority files had just become unreadable to it. That is exactly the silent
  policy reset the identity check guards against, reached by a route the check could not see (it
  runs before the repair, when there is nothing to object to); on Windows it also raced the service
  it had just created for the same port. That process now prints what happened and exits cleanly,
  which is also what stops Task Scheduler recording a failed run at every sign-in for the one
  outcome this is all trying to reach.
- **The macOS `.pkg` no longer installs itself over whatever copy of the app your Mac happens to
  know about.** `pkgbuild` marks a payload bundle relocatable by default, which tells the installer
  to look up the app by its bundle identifier and, if a copy already exists somewhere, install over
  *that* one and ignore `/Applications` entirely. If you had ever launched PrivacyFenceApp.app from
  your Downloads folder, from a still-mounted DMG, or from anywhere else, the installer would
  silently redirect the whole install there while still reporting success. That also skipped
  setting up privilege separation — the package's own post-install step looks for its script under
  `/Applications`, does not find it there, and leaves the install unseparated, which a packaged
  daemon then refuses to serve. The package now declares its payload non-relocatable, so it always
  installs into `/Applications`.
- **`privilege-separation.ps1 disable` no longer breaks the install it is undoing.** `sc.exe stop`
  only asks a Windows service to stop and returns immediately, so `disable` went on to move the
  data directory out from under a daemon that was still running and still holding `settings.yaml`
  open. The move failed — after the marker, the service and the companion's scheduled task had
  already been removed — leaving an install that was neither separated nor whole, with all of its
  data somewhere an unseparated daemon never looks. `disable` now waits for the daemon to actually
  exit, and ends the companion app (which `enable` starts and deleting its task does not stop)
  before moving anything.
- **macOS privilege separation no longer risks running the daemon as `root`.** `launchctl
  bootstrap` starts a LaunchDaemon as root — silently, reporting success — when the account its
  plist names does not resolve for it, and nothing a script can do from outside makes that
  resolution observable beforehand. The daemon then refuses to run as the wrong account on every
  start (it would otherwise seed a fresh default policy over your real one), so the service
  manager restarted it forever and nothing that talks to PrivacyFence could reach it, while the
  install reported itself separated throughout. `enable` now reads back which account the daemon
  actually came up as and restarts it until that is the service account, and if it never is, stops
  the daemon and says so instead of leaving it running with every privilege the install reports it
  dropped.
- **A Windows install that repairs its own privilege separation at startup now says truthfully
  whether it worked.** On a packaged Windows build that finds itself unseparated, the daemon
  elevates the provisioning script through UAC before deciding whether to serve (ADR 0003
  decision 6). The launcher it used never propagated the elevated run's exit code —
  `Start-Process -Verb RunAs -Wait` waits, but without `-PassThru` there is no process object to
  read a code off — so the daemon logged "privilege separation enabled automatically" whether
  the repair completed or died on its first statement. The daemon still refused to serve
  afterwards (it re-checks the machine, which is why nothing shipped unprotected), but the one
  line a user or an operator had to go on said the opposite of what happened. The exit code is
  now propagated, the success message is written only after re-checking the install rather than
  off a return code, and the same correction applies to the companion app's per-user step, which
  no longer tells anyone to sign out and back in unless the group membership really took.
- **A failed privilege-separation `enable` on Windows no longer says why only to a console
  nobody can see.** A `-Verb RunAs` child gets its own console, so neither its output nor its
  errors reached the parent process, the daemon log or a CI artifact — diagnosing a failure meant
  reading machine state afterwards and inferring backwards. The elevated run's six output streams
  are now collected and logged with the failure.
- **A failed privilege-separation `enable` on Windows no longer leaves the install half-moved.**
  The data directory was relocated from `%LOCALAPPDATA%\PrivacyFence` to
  `%ProgramData%\PrivacyFence` before the step most likely to fail on a machine the script has
  not run on before, so a failure after it left a real install's authority directory, audit log
  and MCP token where neither the separated nor the unseparated layout looks for them. The
  service is now created before anything is moved, and every step after the move walks itself
  back — the counterpart of the `disable` fix above, from the other direction.
- **The `/approvals` toolbar and connector icons now stay correct when new approvals stream in
  live.** Leaving the tab open on an empty (or partial) queue used to leave the select-all/
  batch-approve/batch-deny toolbar permanently missing — it was only ever created at first paint,
  and the live SSE re-render had no way to add an element that was never there — and a connector
  with nothing pending at load drew a plain letter badge instead of its real icon for as long as
  the tab stayed open, since the icon-CSS bundle baked into the page also only covered whatever
  was pending at that moment. The toolbar is now always present (hidden until something batchable
  exists) and every bundled connector's icon is now baked in regardless of what's pending, so both
  now update correctly without a reload. Also made the toolbar's own selection count read "10 of
  11 selected" instead of just "10 selected", so a live re-render that changes the true total
  while a selection is in progress can never be mistaken for a shrunk denominator.
- **The local Settings → Auto-accept page names resources again instead of spelling out their raw
  IDs.** Every rule row already resolved a folder/task-list/channel's display name in the
  background — that machinery has existed since P6 — but the row's rendered sentence was built
  from the unresolved value, so the page showed `folder 1CdeFgHiJkLmNoPqRsTuVwXyZ0123456789`
  instead of `folder Groceries` no matter how long the resolver had been running. `rule_sentence`
  now takes an optional pre-resolved display value, and the Auto-accept page passes its own
  resolved value through so the sentence and the copyable raw ID never disagree. The raw ID
  still shows up, in the row's right-click-to-copy tooltip and in the search filter, since a user
  who copied an ID out of a URL should still be able to find its row. The MCP bridge, org mode, and
  the approval-gate confirmation text are unaffected — they keep rendering the raw ID, as before.

## [4.1.2] — 2026-09-20

### Security

- **Confirming an auto-accept rule an AI client asked for now needs the same proof as approving
  one of its writes.** PrivacyFence has two kinds of confirmation dialog and they had been treated
  as one. The kind that follows an **Always allow** click is a second step inside a decision whose
  own approval card already demanded a passkey and an attributable session, so asking again there
  would be a second tap for one decision. The kind an MCP client raises —
  `privacyfence_propose_policy_change`, and the deprecated
  `privacyfence_propose_auto_accept_rule_change` — has no card
  in front of it: the dialog *is* the whole gate, and what it creates is a rule deciding what gets
  approved without asking from then on. Both were exempt from the decide-time checks, because those
  are scoped to a result named `accept`. So on the strongest configuration PrivacyFence offers —
  privilege-separated, `step_up.enabled`, `require_passkey` on, a passkey enrolled — a local
  process holding an unattested session could ask for a rule over MCP and then confirm its own
  dialog, with no passkey and no human. Those dialogs are now marked as what they are, and
  confirming one takes exactly what changing the same setting from the Settings page already takes:
  a session PrivacyFence can attribute to a person, and a passkey wherever `require_passkey` is on
  — regardless of `step_up.scope`, since a rule is not a read or a write but the thing that decides
  which of those you get asked about at all. Org mode gets the passkey half on the same condition
  (it has no session provenance to check — every session there is an IdP authentication).
  **Cancelling is ungated**, for the same reason denying always has been. Found reviewing the
  policy v2 redesign's two new meta-tools against the rest of the self-approval work, before
  they ship together.
- **A packaged install now requires a passkey before it releases anything, out of the box.**
  `step_up.enabled` and `step_up.require_passkey` both default to on for the DMG/`.pkg`, the
  Windows installer and the `.deb` — the same builds ADR 0003 already makes privilege-separated or
  refuses to serve at all, so the credential store the passkey is checked against is out of the
  agent's reach on exactly the installs this switches on. ADR 0003 listed this default under *Out
  of scope* because decision 1 was only half the precondition; the other half is the enrollment
  gate below, without which defaulting this on would have advertised a guarantee a local process
  could defeat by enrolling a passkey of its own. An explicit `enabled`/`require_passkey` in
  `config/settings.yaml` still wins in both directions, and every install seeded from an older
  `settings.yaml.example` has both written out as `false` — so **this changes fresh installs, not
  existing ones on upgrade**. A source checkout, an editable install and `pipx install
  privacyfence` all still default off, for the reason they always have: nothing separates them, and
  a passkey checked against a store the agent can write is a checkbox a local process ticks for
  itself. Setting `require_passkey: true` on an unseparated install is still refused outright at
  startup, naming the fix.
- **The companion app walks you through your first passkey.** A fresh packaged install comes up
  requiring a passkey it does not have yet — a deliberately fail-closed state in which nothing is
  approved and every page says why, but not one anybody would find on their own. The companion now
  asks the daemon at each start whether that is the case and, if it is, opens `/security` with a
  session already minted. It re-offers at every start until something is enrolled and does nothing
  once one is; it stays quiet while privilege separation's per-user half is still pending, since
  until you have logged out and back in there is no page to open yet.
- **The one-time recovery code no longer travels in an HTTP response body on a packaged install.**
  That code removes every passkey enrolled for a principal when spent, which made it a
  credential-store reset token handed to whoever completed an enrollment — including a local
  process that had reached one. The daemon now mints it, has the companion put it in a dialog on
  your own desktop, and only *then* stores it: a code nobody could be shown is never stored either,
  so the install is left able to issue one rather than holding one that exists and cannot be
  produced. If the companion cannot be reached, the passkey is still enrolled and `/security` says
  why no code was issued. Because nothing keeps the plaintext, re-presenting a code means issuing a
  new one, and the companion is where that happens: **New Recovery Code…** on the macOS/Windows
  menu bar, a matching Applications-menu entry on Linux. The daemon asks you to confirm through the
  companion first — issuing one stops whatever you wrote down before from working — and no reply on
  the daemon's own control channel ever carries a code, in either direction, which matters because
  that channel is group-shared with the logged-in user on a separated install. Org mode is
  unchanged (no companion, and the session that reached `/security` is an IdP authentication), and
  so is any non-packaged local-mode install, which autostarts no companion.
- **`step_up.scope` now defaults to `writes_and_pii_reads` rather than `writes`**, in both
  deployment modes. The narrower default was chosen when the adversary in view was a human at the
  keyboard; ADR 0003 adopts a different one — an agent with code execution on the same machine —
  and against that adversary `writes` leaves every read releasable by a session alone, including
  one PrivacyFence itself flagged as carrying personal data. An install with `scope:` written out
  in `config/settings.yaml` or `org_config.json` keeps exactly what it set; only one that never
  expressed an opinion moves, and it moves one rung, not to the widest.
- **A sign-in session is no longer treated as proof that a human asked for it.** Three paths reach a
  local-mode `pf_session`, all by design (ADR 0002 decision 6): the companion's own **Open
  Approvals** item, a bootstrap link a human was handed, and a bare `MINT` on the control channel —
  which privilege separation *widens* to a group the agent is in. Nothing downstream recorded which,
  so all three produced the same object with the same authority, and a local process could release
  the write it had itself requested. Every session now carries a provenance: `human` for one minted
  through the companion (its menu item, confirmed by a call-back to the process the human clicked,
  or `privacyfence-app --print-sign-in-link`, confirmed by the companion's own dialog) and
  `unattested` for everything else. Releasing an approving decision and changing a sensitive setting
  require `human`; viewing and denying are unchanged, so an unattested link still shows what is
  pending and says plainly that it cannot approve it. Enforced on privilege-separated installs —
  since ADR 0003, every packaged one — where the companion this rests on is guaranteed to be
  installed and running; a non-packaged `PRIVACYFENCE_DEV_ALLOW_UNSEPARATED=1` checkout has neither
  a companion nor an `authority/` boundary and is unchanged. See
  `docs/security-and-compliance.md`'s "A session is not a human", including what this deliberately
  does *not* claim about telling the companion apart from the agent.
- **Every sign-in link PrivacyFence issues is now audited, and the recent ones are shown on the
  Passkeys page.** Exactly one of the three ways to a session used to write an audit entry — the
  MCP sign-in-link tool, now removed — and the two silent ones were the two anything on this
  machine could use, so the log recorded the sanctioned path and not the reachable ones. Each mint
  (and each refused attested mint) is now recorded under its own `sign_in_code_minted` decision,
  naming which path asked and whether the resulting session can approve. `/security` lists the
  recent ones, so a link you did not ask for is visible rather than merely inferable.
- **PrivacyFence no longer writes a live sign-in link to disk.** Every startup used to leave the
  current `?bootstrap=` link in `~/.privacyfence/approvals_url` (and `settings_url`), refreshed on
  every restart, in a directory that is group-shared with your login account by design — so any
  program running as you, the AI client included, could read a working session out of it. Those
  files are no longer written, and any left by an older version are deleted the next time
  PrivacyFence starts. The not-authorized page points at the companion app and
  `privacyfence-app --print-sign-in-link` instead; the startup log line names those two rather than
  a link it was never able to print unredacted anyway.
- **Removed: `privacyfence_get_sign_in_link`.** This meta-tool minted a live sign-in link for
  PrivacyFence's own approval and settings UI and handed it to the calling AI client — the exact
  party the credential governs. It existed because a locked-out human had no other way in: the
  daemon is headless and the companion app was optional, "nothing installs or starts it
  automatically yet". ADR 0003 made the companion mandatory and autostarted on all three platforms,
  so that justification expired. `privacyfence_status` now answers an un-onboarded install with
  `next_step: "open_privacyfence_companion"` and no link to relay, and the not-authorized page
  leads with the companion rather than "ask Claude". A human whose companion menu is out of reach
  runs `privacyfence-app --print-sign-in-link` themselves (above). **If your MCP client's tool list
  is cached, it will drop this tool on its next refresh; nothing else calls it.**
- **New: `privacyfence-app --print-sign-in-link`, a way back into the web UI that never routes a
  credential through the agent.** Run it yourself, in your own terminal: PrivacyFence's companion
  app confirms it with you before the link it prints is allowed to approve anything. If nothing
  confirms it, it still prints a link and says what that link is — a view-only session — rather than
  leaving you with nothing when the reason you are locked out may well be that no companion is
  running. This is the break-glass path that replaces asking your AI client for a sign-in link.
- **Enrolling a passkey now needs proof of its own, in both deployment modes.** Removing your *last*
  enrolled credential has always demanded a fresh assertion with it, because letting a session alone
  un-enroll would silently turn a "mandatory" install back into an unenforced one. Adding one had
  exactly the same effect by the shorter route and asked for nothing beyond the session cookie: a
  local process holding a session (ADR 0002 decision 6 names three ways one is reachable by design)
  could enroll a credential it generated itself and then satisfy every step-up check with it,
  including on the strongest configuration PrivacyFence offers — privilege-separated,
  `step_up.enabled`, `step_up.require_passkey` on, and the human's own hardware passkey already
  enrolled. Approvals, and every sensitive settings change behind the same gate, were self-serve.
  Checking harder at verification time cannot close that: registration uses `none` attestation and
  the "user verified" flag is a bit the authenticator sets about itself, which a process that is not
  a browser sets to 1. So `/security` gates the *enrollment* instead. With a credential already on
  file, adding another needs a fresh assertion with one you have, through the same prompt-then-retry
  round trip removing your last one already uses — one extra tap for a human who has a passkey, and
  a prompt a session holding only a cookie cannot answer. With nothing on file there is nothing to
  assert with, so local mode asks the companion app to confirm with whoever is at the login session.
  Refusals are audited (`webauthn_enrollment_refused`), and a successful first enrollment is now
  named as such in its own audit summary. Three limits are stated plainly in
  [`docs/security-and-compliance.md`](docs/security-and-compliance.md) rather than left to be
  inferred: org mode's *first* enrollment has no companion to ask and rests on the IdP session that
  reached `/security` (which is why that document no longer claims a phished IdP session cannot
  satisfy step-up on its own); the companion confirmation raises the cost of forging a first
  enrollment but is not authentication of the companion, which shares an OS user with the agent and
  cannot be told apart from it; and on Linux the confirmation needs `zenity` or `kdialog` — neither
  is a PrivacyFence dependency, and a desktop with neither is told so by name.
- `step_up.scope` takes a third value, `writes_and_reads`, which requires a passkey assertion before
  releasing *any* approving decision — a write, a read PII detection flagged, and a read it did not.
  The two scopes that existed before (`writes` and `writes_and_pii_reads`) both leave
  an unflagged read releasable by a session on its own, which is the right trade only for an install
  that trusts `pii_detector.py` to have flagged everything worth a second factor; this value is for
  the installs that would rather not depend on that. It behaves identically in both deployment
  modes — one `StepUpConfig` and one `webauthn_stepup.is_step_up_required` serve both — and is
  configured the same way every other step-up setting already is: `config/settings.yaml`'s
  `step_up:` section in local mode, `scripts/build_org_bundle.py --step-up-scope writes_and_reads`
  (or the `step_up` section of `org_config.json` directly) in org mode. Denying still needs no
  step-up under any scope, and a read an auto-accept rule already covers never becomes an approval
  in the first place, so no scope asks for a passkey on one. `/security` now states which of the
  three is in force rather than assuming one of the first two.
- The Windows installer now separates the install itself (ADR 0003 decision 4). Setup runs
  `privilege-separation.ps1 enable` as a post-install step with its own elevated token, so a
  Windows install ends up running the daemon under the dedicated `NT SERVICE\PrivacyFence`
  account, with its policy, passkey store and audit key out of reach of the AI client it governs,
  without anybody having to find out that script exists and type it into an elevated PowerShell.
  Windows was the last shipped channel that produced an unseparated install by default. **If that
  step fails, the install fails** — a PrivacyFence that cannot separate itself would still show the
  same approval prompts, accept the same passkey enrollment and write the same audit log while
  meaning something weaker by all three, so it is not installed at all. `enable`'s existing
  refusals are unchanged, which puts a real cost on the table rather than hiding it: **somebody who
  cannot elevate on their own machine can no longer install PrivacyFence on Windows.** The
  non-elevated per-user install tier added in #407 (and preserved by ADR 0002 decision 5a) is
  withdrawn; it could never be separated, because a Windows service runs whatever its `binPath`
  names and an install directory the signed-in user can rewrite hands the agent a way to run its
  own code *as* the service account. Uninstalling is unaffected, and
  `privilege-separation.ps1 disable` still returns any install to the unseparated layout, data and
  autostart task included.
- The Windows installer's "Launch PrivacyFence now" checkbox on the Finish page is gone. On a
  separated install the daemon is a Windows service that `enable` has already started, and a second
  copy launched into the signed-in user's own session is refused outright by the startup identity
  check rather than merely redundant — so the checkbox's only possible outcome was an error
  dialog. The companion tray icon is started by its own scheduled task instead, and the Start Menu
  entries for the settings page and the companion are unchanged.
- Privilege separation no longer gives up when it cannot tell which human an install is for. ADR
  0003 decision 3 splits `enable` into a machine half — creating the service account, moving and
  re-owning the data directory, writing the marker, installing the service — and a per-user half,
  which is only the two steps that need a person: adding them to the `_privacyfence` /
  `privacyfence` / `PrivacyFenceUsers` group, and migrating whatever they had under
  `~/.privacyfence` (`%LOCALAPPDATA%\PrivacyFence`). The machine half now always runs and always
  fully separates the install, so an MDM push, an unattended `apt` upgrade, a root shell or a
  `.pkg` installed with nobody at the console produces a separated install rather than the
  unseparated one each of those used to fall back to. The per-user half is re-runnable on its own —
  `enable --for-user <name>` (`enable -ForUser <name>` on Windows) — and `status` reports the
  interim state as its own answer (`PENDING USER`) rather than as "not separated", because the
  install *is* separated; what is outstanding is one group membership.
- Installing the Debian/Ubuntu `.deb` now separates the install or fails, rather than separating it
  where it can. ADR 0003 decision 5: `debian/postinst` used to end its one separation step with a
  shell `|| true`, so anything that went wrong there left a package that reported itself installed
  and a PrivacyFence whose central claim — the agent cannot approve its own request — did not hold.
  That step is now two, with the two failure policies decision 3 made possible. The machine half
  (`enable --machine-only`) runs on every `configure`, unconditionally, and a failure of it fails
  the package install loudly, leaving dpkg with a half-configured package rather than a silently
  unseparated one. The per-user half keeps its `$SUDO_USER` gate and keeps the right to defer, so an
  unattended install — an MDM push, `unattended-upgrades`, a root shell — still succeeds *and* still
  ends up separated, with only the group membership pending for the companion app to close at the
  first real login session. Re-running the machine half also no longer clears the owner already
  recorded on an install whose per-user half is closed, which is what every upgrade does now.
- The companion app closes that pending half by itself. On start, an install that is separated but
  whose current user is not in its service group gets one elevated `enable --for-user` — macOS'
  own admin-password dialog, a UAC prompt on Windows, `pkexec` on Linux — after which it names the
  one thing no password can do, which is logging out and back in for the new group membership to
  reach the session. It prompts nobody on an unseparated install or on one that is already
  complete, and where there is no way to ask for a password at all (a Linux desktop with no polkit
  agent) it prints the single command to run instead of guessing. "Nobody was logged in at install
  time" therefore stops meaning "this install is unprotected forever".
- The macOS DMG is now the only macOS artifact, and it carries the `.pkg` rather than an app bundle
  to drag (ADR 0003 decision 2). `scripts/build_dmg.sh` now builds the `.pkg` itself and puts it,
  plus the `.mcpb`, on the disk image — nothing else: no `.app`, no `/Applications` symlink, so
  there is no way to install macOS PrivacyFence except through the `.pkg`'s own root-context install
  step. The standalone `.pkg` (`macos-arm64-pkg`) is retired; `macos-arm64` still resolves to the
  DMG, so the download-KPI series is unaffected. The `.pkg`'s conclusion screen also stops telling
  every reader to open the `.mcpb` "next to this installer", which used to be false for anyone who
  had downloaded the standalone `.pkg`.
- A packaged local-mode install that finds itself unseparated no longer serves anything (ADR 0003
  decision 6). This is the backstop for the installs the entries above don't cover — a
  pre-ADR-0003 DMG install upgrading in place, a restored backup, an install where `disable` was
  run and forgotten. On startup, a packaged build attempts this platform's provisioning (the same
  mechanism the install-time entries above describe) and, if it is still unseparated afterward,
  refuses outright — no `/mcp`, no approvals — naming the one command that fixes it. The one-shot
  marker that used to make a declined macOS admin-password prompt permanent is gone: a decline is
  asked again on the next start rather than respected forever, since under this ADR a decline is not
  a configuration, it is an unfinished install. `disable` keeps working — it is how you get your
  data back out from under the service account, which Windows' documented uninstall order needs —
  but stops being a way to keep a packaged daemon running; its own output says so. This refusal is
  unconditional on a packaged build, with no developer override: source checkouts and `pip`/`pipx`
  installs are not packaged builds and are not gated by it at all (ADR 0003 decision 7 — that is how
  org mode is deployed and how the project is developed).
- `step_up.require_passkey` now refuses to turn on for a local-mode install that isn't
  privilege-separated, whether set by hand in `config/settings.yaml` or through the Settings page's
  "turn on step-up" action (ADR 0003, "Why not gate the passkey instead"). A passkey checked against
  a credential store the same account can rewrite was already named, in ADR 0002 decision 6, as
  worse than not having the feature at all — this closes the one place that configuration was still
  reachable. On a packaged install this is unreachable in practice, since the startup refusal above
  already guarantees separation first; it exists for the source-checkout developer path, with the
  same `PRIVACYFENCE_DEV_ALLOW_UNSEPARATED=1` escape hatch (a sibling of the existing
  `PRIVACYFENCE_DEV_ALLOW_INSECURE_IDP`) as an explicit, logged opt-out for local development. A
  non-packaged, unseparated install running with that variable set says so — in the daemon's
  startup log and on `/security` — rather than silently claiming a protection it doesn't have.
- `docs/security-and-compliance.md`, `docs/platform-support.md`, and the Quick Start install
  instructions in `README.md` stop hedging "default-on for macOS/Linux, opt-in for Windows": every
  packaged install on all three platforms now separates itself, unconditionally, as part of
  installing. `pip`/`pipx install privacyfence` stops reading as an answer to "how do I install
  PrivacyFence on my laptop" — it's how org mode is deployed and how the project is developed, and
  it says so where it used to imply otherwise.
- ADR 0003 (`docs/adr/0003-separated-installs-only.md`) decides that every local-mode install
  PrivacyFence ships is privilege-separated, and that a distribution channel which cannot separate
  itself at install time is not published. Today separation is effectively a user choice made by
  file format and dialog box — a macOS DMG separates only if a bare admin-password prompt at first
  daemon start is accepted, a Windows install never separates unless a command is typed by hand into
  an elevated PowerShell, and a pip install has no installer hook at all — while an unseparated
  install renders the same approval UI, accepts the same passkey enrollment and writes the same
  audit log, none of which mean what they say when the daemon and the AI client share a uid. The
  decision retires the macOS DMG in favor of the `.pkg` that already provisions separation as root
  during the ordinary install, makes the Windows installer separate the install itself (retiring the
  non-elevated per-user tier of issue #407, and superseding ADR 0002's decision 5a), stops the
  `.deb`'s postinst from falling back to an opt-in install, splits provisioning into a machine half
  that never needs to know who the human is and a re-runnable per-user half, and has a packaged
  daemon that still finds itself unseparated refuse to serve rather than serve a guarantee it cannot
  keep. Source checkouts and pip installs stay for development and org mode, behind an explicit
  `PRIVACYFENCE_DEV_ALLOW_UNSEPARATED` opt-out that says what it is. No behavior changes with this
  entry — the ADR is the decision, and each platform's half lands in its own change.
- ADR 0002 (`docs/adr/0002-local-mode-trust-boundary-and-companion-app.md`) records the architecture
  decision that follows from the statement above: local mode's trust boundary is the OS user
  account, and a minimal companion app (tray/menu-bar item — Open Approvals, Open Settings, Quit)
  returns as the channel that gets a human into the web UI without a sign-in credential traveling
  through the AI client. It fixes the companion app's dependency budget (a second entry point of the
  existing packaged binary; one platform-conditional tray dependency on macOS/Windows, none on
  Linux), keeps the web app as the only implementation of approvals and settings, and records why
  session minting is made *insufficient* (via the passkey in issue #426) rather than uncallable —
  two processes running as the same user cannot be told apart. Supersedes ADR 0001 in part. No
  behavior changes with this entry; it is the decision the implementation in issues #428 and #426
  will follow. See issue #427.
- Issue #428 Phase 1: local mode's human-authority state — the web-approval bootstrap secret
  (`web_token`), the privacy policy (`config/settings.yaml`), enrolled WebAuthn credentials, and the
  audit log plus its HMAC key — now lives under its own `authority` subdirectory, split out of
  `mcp_token` and the agent's own connector caches/credentials, which stay where they were. A pure
  refactor with no security gain yet — everything still runs as the same OS user until Phase 4 moves
  the daemon to its own account and re-owns this subtree to it — but it isolates that later,
  security-bearing state migration from everything that depends on the storage layout today. A
  pre-4.1 install's existing `settings.yaml`, WebAuthn credentials, `web_token`, and audit history
  are moved into the new location automatically on first startup under this version, so nothing is
  silently reset. See issue #428.
- Issue #428 Phase 2: minting a fresh bootstrap code on demand — once a previous session or link has
  already expired, without restarting the daemon — no longer goes through a persistent `web_token`
  file presented as a `POST /api/bootstrap` Bearer header over the same loopback HTTP port a browser
  uses. It now goes through a new control channel (`web/control_channel.py`): a Unix domain socket on
  macOS/Linux, an ACL'd named pipe on Windows — neither reachable by a browser's own loopback
  connection. `web_token` itself, and the `POST /api/bootstrap` route, are gone. Still no security
  gain alone — the channel is reachable by anything running as the same OS user, agent included —
  but it's the interface issue #428's Phase 3 (companion app) and Phase 4 (privilege separation) both
  need to exist first. The not-authorized page's on-demand recovery command changed to match (`nc -U`
  on macOS/Linux, PowerShell's `NamedPipeClientStream` on Windows — neither needs Python, matching
  the previous `curl`-based command's own no-extra-install posture). See issue #428.
- Issue #428 Phase 3 (ADR 0002): a companion app — `privacyfence-companion`, a second entry point of
  the same packaged application, not a new binary — gives a human a way into PrivacyFence's web UI
  that doesn't route a sign-in credential through the AI client. On macOS/Windows it's a persistent
  tray/menu-bar process (`pystray`, the one platform-conditional dependency ADR 0002 budgets for)
  offering Open Approvals, Open Settings, and Quit; on Linux — no tray, by design — the same three
  actions are a real (no longer `NoDisplay`) Applications-menu entry plus two Desktop Actions,
  invoking `privacyfence-companion --action=...` once and exiting. It mints its own sign-in links
  over the Phase 2 control channel and opens them in the default browser, and can ask the daemon to
  quit over a new `QUIT` command on that same channel (gated by the existing `allow_quit` setting).
  It also runs its own, opposite-direction channel that the daemon's connector OAuth flows
  (`oauth_loopback.py`) now try first before opening a browser themselves — falling straight back to
  today's direct `webbrowser.open()` when no companion is running, still the default until a human
  starts one. Nothing installs or autostarts the companion yet, and it changes no default behavior on
  its own — that inversion, and the privilege separation it exists to serve, is Phase 4. See issue
  #428.
- Issue #428 Phase 4, macOS: `scripts/macos_privilege_separation.sh enable` moves local mode's
  trust boundary off the logged-in user's account. It creates a dedicated `_privacyfence` system
  account, relocates the data directory from `~/.privacyfence` to
  `/Library/Application Support/PrivacyFence` owned by it, and inverts the startup wiring ADR 0002
  describes — the daemon becomes a LaunchDaemon with no login session, and the Phase 3 companion app
  becomes the LaunchAgent that autostarts in yours. Four things the AI client could previously do,
  it now cannot: edit the always-allow rules and PII policy in `config/settings.yaml`, write a
  forged credential into `webauthn_credentials.json` (which is what makes the local passkey in issue
  #426 mean anything), read the audit log's HMAC key, or read the daemon's connector credentials.
  Minting a sign-in session stays deliberately reachable — the companion and the agent run as the
  same user and no permission bit can tell them apart, so the design makes a session *insufficient*
  rather than uncallable (ADR 0002 decision 6). The agent's own `mcp_token` also stays reachable, in
  a group-shared `handoff` directory alongside the control-channel sockets; the MCPB shim and the
  not-authorized page both follow it there. **Opt-in, and staying opt-in for a full release**: the
  migration moves live connector OAuth tokens and `… disable` is the only way back. Root still
  defeats all of it. `… status` audits the on-disk result, and the daemon refuses to start if it
  finds itself running as the wrong account rather than silently seeding a default policy over the
  real one. Linux and Windows are unchanged — the same phase for each is still to come. See issue
  #428.
- Issue #428 Phase 4, Linux: `sudo scripts/linux_privilege_separation.sh enable` does for Linux
  what the macOS entry above does for macOS, in this platform's own idioms — a `privacyfence`
  system account (`useradd --system`, no underscore prefix, which means nothing here), the data
  directory relocated from `~/.privacyfence` to `/var/lib/privacyfence` (FHS 3.0 §5.8) owned by it,
  and the startup wiring inverted: a **system** systemd unit
  (`/etc/systemd/system/privacyfence-daemon.service`) runs the daemon with no desktop session,
  while both pre-existing ways it used to start in yours — the `.deb`'s XDG autostart entry and the
  repo's `--user` unit — are moved aside, since either would start a second daemon as you. It
  closes exactly the same four things, and the layout, modes, marker file and `handoff` directory
  are identical to macOS's; only the root and the account name differ. `privacyfence-companion`
  grows a `--serve` mode, which an XDG autostart entry runs in each desktop session: the
  companion's control channel alone, no tray and no new dependency. That one is not optional —
  a daemon with no desktop session cannot open a browser, so without it connector OAuth for Slack,
  Salesforce and Atlassian would have no way to show you a sign-in page. **Opt-in, and staying
  opt-in for a full release**, same as macOS: the migration moves live connector OAuth tokens, and
  `… disable` (which restores both startup paths it moved aside) is the only way back. Root still
  defeats all of it. See issue #428.
- Issue #428 Phase 4, Windows: `privilege-separation.ps1 enable`, run from an elevated PowerShell
  (the installer now puts it next to the application; a source checkout runs
  `scripts/windows_privilege_separation.ps1`), completes Phase 4 on the last platform — and it is
  the one where the mechanism genuinely differs rather than being differently spelled. The daemon
  becomes a **Windows service** running as the virtual account `NT SERVICE\PrivacyFence`
  (materialized by the Service Control Manager with the service, its own SID, no password for
  anyone to store), the data directory moves from `%LOCALAPPDATA%\PrivacyFence` to
  `%ProgramData%\PrivacyFence`, and the Scheduled Task that used to start the daemon in your
  session is disabled in favor of a new one that starts the companion tray app there instead. It
  closes the same four things — the agent can no longer edit the always-allow rules and PII policy,
  forge a WebAuthn credential, read the audit log's HMAC key, or read the daemon's connector
  credentials — and the marker file, the three directories and the `handoff` contents are identical
  to the other two platforms'.
  What is new is the permission model: Windows has no mode bits, so the layout is NTFS ACLs written
  with `icacls` and re-checked on every daemon start, with `/inheritance:r` first because
  `%ProgramData%` otherwise grants every account on the machine read access by inheritance, and
  `/setowner` because an owner can rewrite an ACL whatever it says — and moving the data directory
  out of `%LOCALAPPDATA%` would otherwise leave it owned by the account being excluded. The
  shared `handoff` directory ends up *tighter* than on POSIX — readable by the new
  `PrivacyFenceUsers` group, not writable, since both control channels are named pipes rather than
  socket files and nothing in your session needs to create anything there.
  Two Windows-only requirements are enforced rather than documented. **A per-machine install is
  required**: a service runs whatever its path names, so separating an install under your own
  profile would let the very client this contains rewrite the daemon's executable and have it run
  as the service account — `enable` reads the install directory's ACL and refuses, which settles
  issue #407's open question as two install tiers rather than dropping the non-elevated path. **And
  the companion is mandatory**, because a service runs in session 0 and cannot open a browser, so
  connector OAuth for Slack, Salesforce and Atlassian goes through it or not at all. **Opt-in, and
  staying opt-in for a full release**, same as the other two; the migration moves live connector
  OAuth tokens and `… disable` is the only way back — run it *before* uninstalling, since uninstall
  leaves `%ProgramData%\PrivacyFence` in place exactly as it leaves `%LOCALAPPDATA%\PrivacyFence`
  today. Administrator still defeats all of it. See issue #428.
- Issue #428 D1: privilege separation on macOS and Linux is now **default-on**, moved up from the
  original plan's 4.2 target rather than waiting the full release cycle the two entries above
  described. `enable`/`disable`/`status` are unchanged and `disable` remains how to opt back out;
  what's new is who runs `enable` and when. On Linux, `debian/postinst` runs
  `privacyfence-privilege-separation enable --auto` on every install and upgrade — it's already
  root at that point, which is exactly what provisioning the account and the system unit needs.
  On macOS, which has no equivalent package-manager hook (a DMG install runs nothing as root), the
  daemon's own startup asks once instead, via the standard admin-password dialog, the first time it
  finds itself unseparated (`privilege_separation.maybe_auto_enable_macos()`); `scripts/
  build_dmg.sh` now bundles `scripts/macos_privilege_separation.sh` and its launchd templates into
  the `.app` so that prompt has something to run — until now, opting in on a DMG install required a
  source checkout. `--auto`, new on both scripts, is what makes this safe to run unattended: it's
  the same `enable`, except anywhere that would otherwise fail on something only a human could
  resolve interactively (no resolvable account owner, no installed executables) it instead logs why
  and leaves the install opt-in, rather than failing a package install or nagging at every daemon
  start. A decline of the macOS prompt is respected and not asked again. This still ships ahead of
  the real-machine verification `docs/platform-support.md`'s "Known open items" describes — the
  automated contract coverage is unchanged, the manual pass against a release build is not done, and
  turning the default on makes running it sooner more important, not less. See issue #428.
- Issue #428 Phase 4, macOS: `scripts/macos_privilege_separation.sh enable` (and D1's auto-enable
  through it) now refuses to elevate a daemon or companion image that anyone but root or `wheel`
  could have rewritten, and `privilege_separation.audit_layout()` re-checks the same thing on every
  daemon start. ADR 0002 §5a asserted that `/Applications` was root-owned the way `/opt` is; it
  isn't — it's `root:admin drwxrwxr-x`, and a drag-installed `.app` is normally owned by the
  installing user, the same account the agent runs as — so nothing previously stopped that account
  from replacing the bundle's executable and getting code execution as the service account once
  privilege separation elevated to it, the identical escalation Windows already refused to permit.
  Corrected in ADR 0002 §5a itself.
- Issue #428 D1 follow-up: the macOS auto-enable prompt above ran whatever
  `scripts/macos_privilege_separation.sh` resolved to through an admin-password dialog without first
  checking what that was — on a packaged install the `.app`'s `Resources/` is as writable as anything
  else the logged-in user owns, and a source checkout never belongs to root at all, so an agent able
  to write either one could get its own script executed as root behind what looked like a routine
  permission prompt. `maybe_auto_enable_macos()` now refuses to elevate a script that is not
  root-owned and not group/world-writable, and, on a packaged install, whose `.app` bundle's
  signature doesn't verify (`codesign --verify --deep`) — anything else logs why and leaves the
  install opt-in, the same fallback `--auto` already takes for every other unresolvable case. A
  source checkout can never satisfy the ownership check, which is deliberate: this prompt now only
  ever runs a script the installer itself shipped.
- Issue #428 D2: a signed `PrivacyFence-<version>.pkg` installer (`scripts/build_pkg.sh`), built
  alongside the DMG in `build.yml`'s release job, is a second macOS distributable that answers the
  D1 entry above's own remaining gap — a DMG install has no root-context step to run `enable
  --auto` from, so D1 could only ask the daemon's own first start to pop an admin-password dialog,
  a real end-to-end path `docs/platform-support.md`'s "Known open items" still records as not yet
  manually verified against a release build. A `.pkg` install already runs as root and already asks
  for an administrator password as the ordinary "Install PrivacyFence" step, so its own
  `postinstall` script (`installer/macos/pkg/postinstall`) runs `macos_privilege_separation.sh
  enable --auto` there instead, resolving the human to provision it for from the logged-in console
  user (`stat -f '%Su' /dev/console`, since a package script has no `$SUDO_USER` the way `sudo`
  does) rather than waiting on a later, unexplained runtime prompt — and the installer's own
  welcome/conclusion pages (`installer/macos/pkg/resources/`) say what that means and how to
  reverse it, instead of a bare OS password dialog with no PrivacyFence-specific text at all. Never
  fails the package install over a privilege-separation hiccup — every failure path in the
  postinstall script logs and exits 0, same posture `enable --auto` already takes for itself. The
  DMG remains the primary distributable and is unaffected; the `.pkg` is an additional,
  fully-automated-install option, covered the same two-tier way the DMG already is
  (`test_macos_pkg_smoke.py`, structural, in `build.yml`'s release path; `test_macos_pkg_install.py`,
  a real `sudo installer -pkg ... -target /` with no separate `enable` call, in the weekly
  `macos-graphical-session.yml`). See issue #428.
- Issue #428 D2 follow-up (B1): `test_macos_pkg_install.py` — the real install above ran for the
  first time against a real `/Applications` path and found `enable` always refused to separate
  anything installed there. `require_trusted_image()` walks every ancestor directory up to `/`, and
  `/Applications` itself is `root:admin drwxrwxr-x` on every real Mac — group-writable by the same
  `admin` account the agent runs as on a typical single-user machine — so the walk always failed at
  `/Applications` itself, regardless of how the `.app` inside it was owned. This wasn't specific to
  the `.pkg`: the same `require_trusted_image()` call is what D1's own daemon-triggered runtime
  prompt and a human running `enable` by hand against a real drag-installed copy both go through
  too, so a real `/Applications` install could never actually have separated under any of the three
  paths — the gap `docs/platform-support.md`'s "Known open items" already flagged as unverified
  against a release build turned out to hide a real dead end, not just missing coverage.
  `macos_privilege_separation.sh`'s `enable` now copies the image — as root, immediately, while it
  already has the administrator authentication this command required to run at all — into a fresh
  root:wheel-owned `TRUSTED_IMAGE_DIR` (`/Library/PrivacyFence/image`) before trusting anything, and
  points the LaunchDaemon/LaunchAgent at the copy; `require_trusted_image()` now runs against that
  copy, not wherever `--app`/`--daemon-exec`/`--companion-exec` originally pointed.
  `test_macos_graphical_session_autostart.py` no longer needs its own pre-staging workaround
  (`_stage_as_root`) to get past this check — it now hands `enable` a plain, `/tmp`-extracted,
  user-owned copy directly, the real DMG-drag-install shape, and asserts the running daemon/companion
  actually execute from the staged copy. One real consequence: once separated, replacing
  `/Applications/PrivacyFenceApp.app` in place (a fresh DMG drag) no longer takes effect on its own —
  a separated install keeps running the staged copy until `enable` is run again, which is the correct
  cost of closing this rather than a regression to work around (auto-refreshing from an
  already-elevated process would mean trusting `/Applications` again, silently). See issue #428.
- Issue #428 D2 follow-up (download surface): the `.pkg` built above was uploading to R2 correctly
  but was invisible everywhere a person would actually go looking for it — `scripts/
  r2_release.py`'s `_INSTALLERS` (what `finalize` reads to decide a release's `manifest.json`, the
  one thing the download page, `/api/releases`, and the Worker's own `/download/<channel>/<id>`
  route all resolve through) recognized only the DMG/`.exe`/`.deb`, so a `.pkg` sat in the bucket
  with no id, no listing, and no route to it — the first alpha built with #428 D2 (`v4.1.0a3`)
  shipped exactly that way. `.pkg` is now a fourth recognized pattern there, given its own artifact
  id (`macos-arm64-pkg`) distinct from the DMG's `macos-arm64` — deliberately *not* added to
  `REQUIRED_ARTIFACT_IDS`, so a pkg-signing-cert gap or a pkg-specific smoke-test failure can never
  block the DMG/`.exe`/`.deb` from reaching "latest" the way a missing *mandatory* installer does;
  `finalize` already worked this way for every optional (non-manifest) upload, this just adds a
  manifest-visible middle tier between "counted and required" and "never counted at all".
  `website/download/download.js` needed no logic change to pick this up — its own "nothing about a
  release is hardcoded here" design (each manifest artifact renders its own card) already covered
  it, so this only adds `cloudflare/downloads/src/artifacts.ts`'s `.pkg` `Content-Type` mapping and
  a `PLATFORMS` display-name entry for the new id, both purely additive. `README`s aside, this
  release-side fix does not retroactively fix `v4.1.0a3`'s own manifest — a manifest is written
  once by `finalize` and the bucket's contents for that version are otherwise immutable — the `.pkg`
  becomes visible starting with the next tag `finalize` runs against with this fix in place. See
  issue #428.
- Issue #428 B4: the control channel's `QUIT` command is now refused unconditionally on a
  privilege-separated install, regardless of `allow_quit`. The control socket is `0660`
  group-shared after separation so the companion can still reach it, which puts the agent in the
  same group too; since a clean exit is exit 0, neither systemd's `Restart=on-failure` nor
  launchd's `SuccessfulExit: false` restarts a daemon stopped this way, so one `QUIT\n` on that
  socket was a standing, agent-reachable way to turn the privacy gate off entirely — exactly the
  capability privilege separation exists to take away from the agent. The error now names this
  platform's own service-manager command (`PlatformLayout.stop_command`, new alongside
  `start_command`/`status_command`) instead: a system service is the service manager's to stop,
  not this channel's. See issue #428.
- Org mode: a new `step_up.require_passkey` config flag (`--step-up-require-passkey` in
  `build_org_bundle.py`) closes the WebAuthn step-up gate's IdP-reauth fallback for organizations
  that want hardware-bound passkeys as a hard requirement before releasing a write approval.
  Previously, step-up accepted either a passkey assertion or a fresh IdP re-authentication
  unconditionally, even for an org that had enabled step-up specifically to defend against a
  compromised or phished IdP session — a principal with no enrolled passkey silently fell back to
  the weaker path. With `require_passkey` set, that fallback is gone entirely (the IdP step-up
  endpoint itself refuses, not just its link), and a principal with no enrolled passkey gets a
  hard failure pointing at `/security` to enroll one instead. Off by default. See issue #406.
- `web/server.py`'s module docstring no longer claims `/settings` stays unmounted in org mode
  because its CSRF model can't generalize to org mode's per-session cookie — `org_session.py`'s
  `check_csrf` already does that double-submit check, the same shape `session_auth.check_csrf`
  uses in local mode. The real, still-open gap is deciding which of `routes_settings.py`'s ~30
  actions are per-principal versus install-wide/admin-only and wiring `Principal.is_admin` into
  authorizing the latter, which the docstring now says instead. `docs/org-mode-setup-guide.md`
  gains a new §9 explaining where PII/privacy policy (install-wide, from the server's own
  `config/settings.yaml`, needs a daemon restart to change, and defaults to `block` for any group
  absent from that file — unlike local mode's `allow`) and auto-accept rules/grants (per-principal,
  under that user's own `users/<principal>/config/settings.yaml`) actually live today, since
  neither has a browser page of its own yet. See issue #400.
- Org mode now has a read-only `/settings` page, linked from `/approvals`'s footer: every
  signed-in principal can review and remove their own auto-accept rules and trusted-resource
  grants (never another principal's), and an admin (`Principal.is_admin`) additionally gets
  `/settings/privacy`, a read-only view of the effective install-wide PII/privacy policy that
  names which groups are explicitly configured versus silently relying on org mode's fail-safe
  `block` default. Removing a rule or grant goes through the same CSRF/origin checks as
  `/approvals` and is written to the audit log. Fixes a related bug found while building this:
  every org principal but whichever one a `local`-mode `run_app()` happened to initialize for
  privacy-filter purposes was silently falling through to an unconditional "allow" for every PII
  category, the opposite of org mode's intended fail-closed default — every org principal's
  privacy-filter state is now populated (from the real install-wide policy, not an unconfigured
  per-user file) the same way their auto-accept rules already were. Editing either surface from
  the browser remains out of scope for this first cut. See issue #400.
- Org mode's `/settings/privacy` is now editable by an admin, not only readable: each privacy
  group's default policy, each category's policy, the PII-detection master switch and its two
  individually-toggleable categories. This closes the question the read-only first cut above left
  open — whether the UI writes `settings.yaml` and demands a daemon restart, or the filter learns
  to reload. It reloads: the change is written to the server's own `settings.yaml` atomically and
  then applied to every principal in the running process, so it governs everyone's next request
  with no restart. Every change is written to the audit log under the admin who made it, and every
  audit entry recorded afterwards carries the new policy fingerprint
  (`AuditEntry.security_config_hash`) rather than the one loaded at startup. The write endpoints
  re-check `Principal.is_admin` themselves through `org_settings_scope.is_action_permitted` — the
  page being reachable is not what authorizes the write — on top of the same CSRF and same-origin
  checks `/approvals` uses. Fixes two bugs found while building it: the org `/settings` pages'
  inline stylesheet carried no CSP nonce, so both rendered unstyled under the app's own
  `style-src-elem` policy; and `pii_detector`'s per-principal state was never initialized from the
  install-wide `settings.yaml` for any org principal, so a category an admin had turned off
  install-wide stayed on for everyone (fail-closed, so nothing was let through that shouldn't have
  been, but not something an editable page could ship on top of). Install-wide log level and the
  Calendar free/busy toggle remain admin-only-in-principle but unwired — neither is privacy policy
  and each needs a reload path of its own. See issue #400.
- Issue #426 Phase 1: `StepUpConfig` (the WebAuthn step-up decision, previously org-mode-only) moves
  out of `org_mode.py` into a new `step_up_config.py`, and local mode gets its own entry point,
  `from_local_config`, reading a new `step_up:` section of `config/settings.yaml` (`enabled`,
  `scope`, `rp_id` — defaults to `localhost`, needing no TLS — `rp_name`, `require_passkey`).
  `web/routes_security.py`'s `/security` enrollment page and its `/api/security/webauthn/*` routes
  are now mode-agnostic — `build_routes` takes a principal/session resolver instead of an
  `OrgSessionStore` directly — and are mounted in local mode too, linked from the Settings page's
  General tab. This is enrollment only: nothing in local mode yet checks for or demands an
  assertion before releasing an approval (that's Phase 2), and `require_passkey` has no enforcement
  path there either (Phase 3) — an enrolled local-mode passkey today is inert, not a control
  already in effect. This phase was gated on issue #428's Phase 4 (privilege separation) having
  landed for the platform in question, since local mode's credential store is otherwise writable by
  the same agent the check is meant to defend against — see issue #426 for the full dependency
  reasoning, and the "Local-mode trust boundary" section of `docs/security-and-compliance.md` for
  what still doesn't hold until later phases land. See issue #426.
- Issue #426 Phase 2: local mode's `/api/approvals/{id}/decide` endpoint (`web/routes_approvals.py`)
  now demands a fresh WebAuthn assertion before releasing an approving decision (`accept`/
  `accept_all`) on a write, or on a PII-flagged read when `step_up.scope` is set to
  `writes_and_pii_reads` — ported from `web/routes_org_approvals.py`'s own decide-time gate, minus
  the IdP re-authentication fallback local mode has no equivalent of. A first attempt with no
  `webauthn_assertion` gets a `428` carrying fresh assertion options when a passkey is enrolled; a
  second attempt with a valid, decision-bound assertion completes the decision. `deny` never needs
  step-up. This is still opt-in machinery, not the guarantee issue #426 exists for: with no passkey
  enrolled, the `428` has no options to offer and the decision is let through unguarded rather than
  left permanently stuck — the one place step-up stays evadable at this phase, closed by Phase 3's
  `require_passkey` enforcement, not this one. See issue #426.
- Issue #426 Phase 3: `step_up.require_passkey` is now enforced in local mode, on both surfaces an
  agent could otherwise use to route around it. `web/routes_approvals.py`'s decide endpoint
  hard-fails (`403`, naming `/security`) instead of letting an approving decision through unguarded
  when nothing is enrolled — closing Phase 2's own deliberate gap. `web/routes_settings.py`'s
  sensitive settings actions (the rule-row, grant, policy and PII actions in its new
  `_SENSITIVE_ACTIONS`, out of the dispatcher's ~30) now demand the same fresh assertion before
  applying, so adding an always-allow rule or a broader grant can no longer substitute for a forged
  approval; a test asserts every allowlisted action is classified sensitive-or-not, failing when a
  future action lands in neither set. `web/routes_security.py` gates deleting your *last* enrolled
  credential behind a fresh assertion too, regardless of `require_passkey` — removing it is what
  would silently turn a mandatory install back into an unenforced one. A daemon started with
  `require_passkey` on and nothing enrolled still starts (refusing to boot would remove the only path
  to `/security` that fixes it) but logs a warning and shows a new persistent banner
  (`web_shell.wrap`'s `banner_html`) on every `/approvals`/`/settings` page until a passkey is added.
  See issue #426.
- Issue #426 Phase 4: tamper-evidence, recovery, and an honest write-up for local-mode step-up.
  Enrolling or removing a passkey, spending a recovery code, and `step_up.require_passkey` itself
  being turned on or off (at this phase, observable only at daemon startup, since there was no UI
  path to flip it at all yet — see `step_up_config.py`; B9 above adds one for turning it on) are all
  written to the audit log. Turning the requirement off latches a
  persistent banner on `/approvals`/`/settings` and a daemon-log warning that survives further
  restarts, not just a one-time audit line, until a later startup turns it back on. `web/
  routes_security.py`'s enrollment flow now issues a one-time recovery code — shown to the browser
  exactly once, stored only as a salted hash — the moment a principal doesn't have an unused one on
  file, and a new `POST /security/recover` endpoint trades a valid code for the removal of every
  credential enrolled for that principal, no WebAuthn ceremony required, so someone who loses their
  only authenticator (a new machine, a wiped TPM) has a sanctioned way back in instead of the
  shell-edit-and-restart door this feature exists to close. `docs/security-and-compliance.md` gets a
  new "Tamper-evidence and recovery" subsection and an honest revision of the MCP-issued-sign-in-link
  net-effect paragraph: with privilege separation active and `require_passkey` on, a session can no
  longer release a gated write or loosen policy on its own, though it can still be minted and still
  reaches the review screen. See issue #426.
- `docs/security-and-compliance.md`'s "What it deliberately does not close" paragraph named
  "integrity is the strong guarantee — the agent cannot approve its own request" as an unconditional
  property. #426 Phase 4 (above) revised the neighboring sign-in-link paragraph to say this holds
  only with privilege separation active, `step_up.enabled`, `step_up.require_passkey`, and a passkey
  enrolled all together — but left this sentence unrevised, so it still overstated the guarantee.
  It now names the same four preconditions and says plainly that on a default install, where none of
  them holds, a session alone is still sufficient to approve its own request. Nothing about the
  implementation changed; this corrects what is claimed for it.
- B9 of the 4.1.0 action plan: local mode's step-up requirement can now be turned on from the
  Settings page, not only by editing `config/settings.yaml` and restarting the daemon — #426 shipped
  the whole enforcement chain and then defaulted it off with no way to flip it back on short of a
  shell, which on a privilege-separated install means `sudo` and a text editor for the release's own
  headline security feature. Once a passkey is enrolled at `/security`, the General page's Security
  card gets a "Turn on" control (`enable_step_up`) that sets `step_up.enabled` and
  `step_up.require_passkey` together and takes effect immediately, with no daemon restart — the next
  write approval already demands the assertion. The action is refused, config untouched, unless a
  passkey is already enrolled, and is itself an audited, step-up-gated sensitive settings action once
  step-up is already on. One-directional by design: turning the requirement back off still has no UI
  path and remains a `config/settings.yaml` edit plus a restart, which is what keeps the existing
  "treat this install as compromised" banner meaningful — a disable it observes still can never have
  come from a browser control. See `step_up_config.py`'s `LiveStepUpConfig`.
- B10 of the 4.1.0 action plan: on a privilege-separated install, the companion app's own control
  channel (`OPEN <url>`, `web/control_channel.py`'s `CompanionChannelServer`) now refuses a
  connection unless it comes from the daemon's service-account uid. The socket is `0660`
  group-shared with the agent (same as the daemon's own MINT/QUIT channel), and before separation
  that sharing is exactly ADR 0002 decision 6's deliberate trade-off — companion, agent and daemon
  are all one uid, so no peer check could tell them apart. Separation changes that for this one
  channel: the daemon moves to a different account while the companion and the agent stay on the
  logged-in user's, so `SO_PEERCRED`/`LOCAL_PEERCRED`'s uid becomes meaningful here for the first
  time, and an agent sharing the group could previously send `OPEN` itself to drive the human's
  browser to an attacker-chosen http(s) URL. The daemon's own MINT/QUIT channel is unchanged — ADR
  0002 decision 6 still applies there. See `privilege_separation.service_account_uid()`.
- B11 of the 4.1.0 action plan: `PRIVACYFENCE_SYSTEM_ROOT` (`privilege_separation.py`'s
  test/development escape hatch for relocating a separated install's authority root) is now
  refused on a genuinely separated install instead of being honoured unconditionally. The
  daemon's own environment is controlled by launchd/systemd, but the companion app and the MCPB
  shim read this variable too, and *their* environment is whatever the signed-in user's session
  set — exactly the boundary privilege separation exists to hold. `system_root()` and the shim's
  `privilegeSeparationRoot()` now check the platform's real default root for an already-provisioned
  marker before trusting the override; once one exists there, a user-session process can no longer
  redirect itself onto a root it controls instead of the one the installer provisioned and locked
  down. The override still works exactly as before on the common case — a dev/CI machine, which
  has no real marker at that literal system root to begin with.
- B13 of the 4.1.0 action plan: the Slack/Salesforce/Atlassian OAuth loopback listener
  (`oauth_loopback.py`) no longer inherits `HTTPServer.allow_reuse_address`. On a privilege-separated
  install the agent is a different, less-trusted process than the daemon (ADR 0002) and could bind
  the fixed redirect port first; PKCE already stops it from completing the exchange, but leaving
  address reuse on meant the daemon's own bind() could still silently succeed over that squatted
  port on Windows, where `SO_REUSEADDR` on a *new* socket lets it steal a port another socket is
  actively listening on regardless of that socket's own options — leaving it undefined which of the
  two processes actually received the provider's callback. With reuse off, that bind() now always
  fails, which the existing actionable `OAuthLoopbackError` already reports.
- B20 of the 4.1.0 action plan: `web/org_settings_scope.py`'s `PER_PRINCIPAL_ACTIONS` allow-list
  named `add_rule_row`/`update_rule_row`, the grant equivalents, and the connector actions as
  permitted for any signed-in principal, but `web/routes_org_settings.py` only ever wired routes
  for removing a rule row and removing a grant row — the allow-list had run ahead of the routes.
  No route currently calls `is_action_permitted` with any of the unwired action names, so nothing
  was actually reachable, but a route added later in good faith could have trusted the allow-list's
  "yes" without noticing no implementation backed it. `PER_PRINCIPAL_ACTIONS` now holds exactly the
  two actions with a real route; the rest moved to a new `PER_PRINCIPAL_ACTIONS_UNROUTED` set that
  `is_action_permitted` denies until each one gets its own route and moves over.
- B23 of the 4.1.0 action plan: local mode's `/approvals` page now says, once, when step-up isn't
  actually protecting anything — B9 gave the requirement a browser-reachable on switch, but the
  default is still off and nothing said so. The two banners that already existed both fired on
  transitions or misconfigurations (`step_up_config.py`'s `local_enrollment_banner` once
  `require_passkey` is already in force and nothing is enrolled; `webauthn_stepup.py`'s
  `step_up_disabled_notice` once a disable transition has been latched), so a fresh install — or any
  install that has simply never turned this on — showed an approvals page that looked complete while
  an agent session could still approve its own writes, with no hint beyond the Security card in
  Settings. A new `StepUpConfig.off_notice()` fires exactly when step-up isn't genuinely required
  (`enabled and require_passkey` together), and `/approvals` renders it as a dismissible strip
  (`web_shell.wrap`'s new `dismissible_notice_html`) with a link to turn it on — advisory, not an
  alarm, so it stays dismissed in that browser once seen rather than nagging on every visit for as
  long as the install stays in its default state.
- Approval binder, Phase 5: `docs/approval-list-ui-ux.md`'s "there is intentionally no Allow action
  on the list" — true up through Phase 2, superseded by Phase 3's batch approve — is replaced with
  the rule that actually holds, **no approval without disclosure**: what the binder discloses
  inline, which approval kinds it refuses to batch, and why. `docs/security-and-compliance.md`
  gains a new "The approval binder's single assertion" subsection stating what one WebAuthn
  assertion over a whole selected set establishes (the same freshness and user-verification
  `step_up.enabled` already requires per decision, now bound to an exact, tamper-evident set) and
  what it does not (per-item attention) — framed against [ADR
  0002](docs/adr/0002-local-mode-trust-boundary-and-companion-app.md) decision 6's own
  integrity-strong/confidentiality-weak asymmetry rather than as a new claim. No behavior changes
  with this entry.
- **The self-approval review's Phase 3: the settings surface outside the generic dispatcher is now
  gated too.** `POST /api/settings/org_config/upload` had its own route (a multipart upload, not a
  JSON action) and, for that reason alone, bypassed both the passkey step-up check and the
  human-session check every `_SENSITIVE_ACTIONS` entry already goes through — even though an
  uploaded organization config bundle can rewrite the PII policy, every auto-accept rule, and every
  connector's OAuth client config in one shot. It now needs the same fresh WebAuthn assertion
  (`step_up.require_passkey`) and the same human-attributable session (`require_human_session`) as
  any other sensitive settings change, bound to that exact upload's bytes so a completed ceremony
  can't be replayed to install a different file. Installing the *first* signed bundle an install has
  ever seen also pins its signing key going forward (trust-on-first-use) — this route now asks for
  an explicit confirmation before that one-way pin happens, rather than letting it happen silently as
  a side effect of an upload; `install_org_config_bytes` itself, and `daemon_main.load_org_config`'s
  own hand-edited-file path, still pin unconditionally, since placing a file on disk directly already
  needs access an HTTP request from an agent doesn't have.
- `toggle_connector` — classified non-sensitive on the reasoning that "an agent that already has
  connector access gains nothing new by flipping it" — only actually held for the disable direction:
  the same ungated action re-enabled a connector a human had deliberately switched off, which is
  exactly access the agent didn't already have. It's now two actions, `enable_connector` (sensitive,
  gated the same way as any other `_SENSITIVE_ACTIONS` entry) and `disable_connector` (not, same as
  before).
- `TestSensitiveActionsCoverAllAllowedActions`'s ratchet only ever covered the generic
  `POST /api/settings/{action}` dispatcher's own action names — exactly how `org_config_upload`
  bypassed it above by having a route of its own. A new `TestBespokeRoutesAreClassified` walks the
  actual `Route` objects `web/routes_settings.py`'s `build_routes()` returns and fails the moment a
  future bespoke POST route lands with no matching entry in `_BESPOKE_SENSITIVE_ROUTE_PATHS`/
  `_BESPOKE_EXEMPT_ROUTE_PATHS`, the same way the existing ratchet already fails on an unclassified
  `_ALLOWED_ACTIONS` entry.

### Added

- **A step-by-step install guide, one section per platform**
  (`docs/getting-started.md`). The README's Quick start already had the shape of each install, but
  it interleaves each step with the reasoning behind it — why privilege separation is mandatory,
  why PrivacyFence will not hand a sign-in link to the AI client it governs — which is the right
  thing for a README and the wrong thing to follow with an installer already open. The new guide is
  the same three installs written as instructions: what to download, what to double-click, what you
  should see after each step, when to log out and back in and why, how to install
  `PrivacyFence.mcpb` into Claude Desktop (including the Windows case where no `.mcpb` file
  association exists and the installer offers File Explorer instead), how to point Claude Code at
  the daemon's `/mcp` endpoint with the `mcp_url`/`mcp_token` handoff files on each platform, and
  the shared first-run steps — enrolling the passkey a packaged install approves nothing without,
  installing an organization configuration bundle, authenticating connectors, and answering a first
  approval. It ends with per-platform "is it working?" checks and a symptom/cause table for the
  failures that actually strand a new install: no tray icon, a client that sees no tools, a
  *Permission denied* on `mcp_token` that means nobody logged out and back in, and the Linux
  `zenity`/`kdialog` gap that refuses a first passkey enrollment. Linked from the README's Quick
  start and Documentation list, and from `docs/README.md`'s Start here.

- ADR 0005 (`docs/adr/0005-moving-the-approval-decision-off-the-device.md`) asks, and does not yet
  answer, whether local mode's approving decision should be rendered and answered on a device the
  agent does not run on. **Proposed, not accepted — no behavior changes with this entry.** It is
  written now because the same question had been deferred in one line three times (ADR 0002's *Out
  of scope*, ADR 0003's, and this release's self-approval hardening work), each time to "its own
  issue" that was never opened, and because the hardening that shipped in this release is what
  makes the question answerable: with the credential store behind a uid boundary, enrollment gated,
  the passkey on by default and sessions carrying a provenance, the same-machine gate is about as
  strong as a same-machine gate gets — which is the position from which its ceiling can be measured
  rather than guessed at. The ADR states that ceiling plainly (an adversary running as you can be
  present for any proof you give, including the render of the sentence your passkey signs), weighs
  a paired phone over push against a second device on the local network against a display-carrying
  hardware authenticator against doing nothing more, recommends the LAN option, and lists what
  would have to be true before any of it could be accepted. Nothing in the shipped hardening is
  wasted either way: an install with no second device keeps exactly what it has today.

- Policy v2 redesign, P3: a new `policy/engine.py`/`policy/compat.py` evaluator for auto-accept
  rules, built on the P1 tool registry and P2 scope/condition selectors, now runs alongside the
  existing `AutoAcceptEvaluator` on every gated call (`gate.py`, shadow mode). Nothing on disk
  changes, and nothing about what auto-accepts changes by default: the existing evaluator keeps
  deciding, and a disagreement between the two is logged once at `WARNING` (operation key, each
  side's matched rule, a redacted context fingerprint — never call content) rather than acted on.
  A new `policy.engine: v1 | v2` key in `config/settings.yaml` (default `v1`) is the switch for
  when the new evaluator becomes authoritative instead; flipping it back to `v1` is the documented
  rollback, no release needed.
- Policy v2 redesign, P4: `config/settings.yaml` gains an on-disk `auto_accept:` v2 rule format
  (`policy/store.py`). On first startup under this version, every existing `auto_accept_rules`/
  `auto_accept_grants` entry is compiled and merged into it once (`policy.compat.migrate_to_policy_v2`)
  — the original file is backed up to `settings.yaml.bak` first, and the migration is provably
  behavior-preserving: the v2 rules it writes are exactly what P3's shadow-mode compiler already
  produces from the same v1 config. `auto_accept_rules`/`auto_accept_grants` themselves are left on
  disk untouched and still fully readable/editable by hand — nothing about which engine decides
  changes here (`policy.engine` still governs that, per P3). If any migrated rule's expansion now
  names a destructive (`delete`) or send (`send`/`draft`/`share`) verb — e.g. a sandbox-folder
  "Write" grant, which already silently includes deleting spreadsheet rows/columns — the Settings
  page shows a one-time dismissible notice listing exactly which rules, so a user finds out in
  those terms rather than discovering it later.
- Policy v2 redesign, P6: the settings page's per-connector **Auto-accept Rules** sidebar (one page
  per connector, its own **Trusted `<Resource>`** grant sections, `rule_type`/`value` rows, and
  read-only "Governed by Drive" pointer pages for Sheets/Docs) is replaced by a single **Auto-accept**
  page — one filterable list across every connector, each rule rendered as a plain-language sentence
  with color-coded verb chips and an "Unblocks N tools" disclosure naming exactly which tools it
  covers before you decide to keep or remove it. Rules are added and removed straight against the
  on-disk v2 `auto_accept:` schema (`policy/store.py`, `policy/propose.py`) rather than
  `auto_accept_rules`/`auto_accept_grants` — the first surface this redesign actually writes through.
  This also makes three previously-ungovernable operation groups configurable for the first time —
  Apps Script's three tools (by script id, a new `apps_script.project` scope) and Gmail's filter
  tools/Slack's group-chat tool (two new honestly-unconditional scopes,
  `gmail.anything`/`slack.anything`) — none of which any surface, including a hand-edited
  `config/settings.yaml`, could configure auto-accept for before. `gate.py` now checks a rule written
  here unconditionally, regardless of `policy.engine`, since a rule using one of these three new
  scopes has no v1 equivalent to be shadowed against. Org mode's own, separate per-principal settings
  page (`web/routes_org_settings.py`) is unaffected — it still edits `auto_accept_rules`/
  `auto_accept_grants` directly and keeps working exactly as before.
- Policy v2 redesign, P7: the MCP bridge gets the same one-shape write path the Auto-accept Settings
  page (P6) already has. Two new tools, `privacyfence_list_policy`/`privacyfence_propose_policy_change`,
  read and write straight against the on-disk v2 `auto_accept:` section by scope (`group`, e.g.
  `drive.folder`) and verb, rather than choosing between a `target: "rule"` and a `target: "grant"`
  half of two older config sections; each rule carries a stable id a follow-up `update`/`remove`
  call can target. `privacyfence_check_policy` gains `matched_rule_id` alongside its existing
  verdict, checked against the same rules the real gated call would use, so a planning agent can say
  *why* a call will pass. A verb a named scope type cannot govern is rejected before any
  confirmation dialog is shown, closing the write-time half of what this redesign's F5 found:
  `apps_script.*`/`gmail.create_filter`/`gmail.update_filter`/`slack.create_group_chat` previously had
  no configurable rule *and* nothing stopping one from being written anyway.
  `privacyfence_list_auto_accept_rules`/`privacyfence_propose_auto_accept_rule_change` are kept,
  unchanged, as deprecated aliases for one minor release — an old-shape write still lands the same
  rule the new engine recognizes.
- Policy v2 redesign, P8: every audit log entry for an auto-accepted decision now carries a
  `rule_id` — the on-disk v2 rule's own stable, content-derived id — alongside the existing
  (and, per F9, possibly ambiguous) rule name, whenever the decision resolves to exactly one rule
  row rather than being guessed. The Auto-accept Settings page (P6) uses it to show each rule's
  own usage — "Matched Nx, last \<when\>" — and flags a rule that has never matched with a
  distinct badge next to its existing Remove link, so a rule list becomes something a person
  maintains rather than one that only ever grows. No behavior change to what auto-accepts: this is
  attribution and staleness reporting only.
- Policy v2 redesign, P9 (final phase): the two remaining v1 writers — the approval popup's own
  **Always allow** button and org mode's per-principal settings page (`web/routes_org_settings.py`,
  untouched by P6) — are ported onto the same v2 primitives P6/P7 already used
  (`policy/propose.py`, `policy/describe.py`, `auto_accept.add_policy_v2_rules`), then
  `AutoAcceptEvaluator`, `resource_grants.py`, `policy/compat.py`'s shadow-mode comparison, and the
  `policy.engine: v1 | v2` switch are deleted. `resource_grants.py`'s manifest survives as
  `policy/resource_registry.py`, with its resolver callbacks intact, for the three call sites that
  still need it (migration, audit-log/Settings name resolution, and the deprecated bridge aliases'
  grant-shaped input) — nothing evaluates a grant against a live call through it anymore, that
  moved to `policy/engine.py` back in P3. `docs/always-allow-rules-reference.md` is now generated
  from the scope/tool registry (`scripts/generate_always_allow_reference.py`) rather than
  hand-maintained, with a CI test failing on drift; `docs/TECHNICAL_REFERENCE.md`'s two auto-accept
  sections become one. Fixes a latent bug found while porting org mode: `daemon_main.py`'s org
  principal loader never ran P4's migration, only local mode's startup path did, so an org
  principal's hand-edited v1 config could go un-migrated indefinitely. See
  [ADR 0004](docs/adr/0004-retire-the-v1-auto-accept-config-model.md) for the full decision record,
  including why this phase's scope grew beyond its one-paragraph charter.
- Gmail draft bodies (`body_markdown` on all 6 draft tools) now support `# Heading 1`/`## Heading 2`
  syntax, rendered as Gmail's own "Large"/"Huge" font-size compose presets (not raw `<h1>`/`<h2>`
  tags, which render inconsistently across mail clients). See issue #414.
- Calendar events can now be given a color. `calendar_create_event`/`calendar_update_event` accept
  a `color` parameter, and a new `calendar_set_event_color` tool changes just that field on an
  existing event, mirroring `calendar_set_event_visibility`. A new `calendar_list_colors` tool
  lists Calendar's fixed color palette (id, name e.g. "Tomato", hex background/foreground) so a
  color can be picked by name instead of a numeric id. See issue #414.
- Calendar recurring-event management. `calendar_create_event` accepts a new `recurrence` parameter
  (RRULE/EXDATE/RDATE/EXRULE lines, e.g. `"RRULE:FREQ=WEEKLY;COUNT=10"`) to create a recurring
  series. `calendar_update_event` and a new `calendar_delete_event` tool both accept a `scope`
  parameter (`"this"` default, `"following"`, or `"all"`) matching Google Calendar's own edit
  picker, plus `send_updates` for attendee notification control; the approval popup gets a new
  "Applies to" row showing which occurrences a scoped change covers. "This and following" splits
  the series by ending the old one with an RRULE `UNTIL` and (for updates) inserting a new series
  from that point — Google Calendar's own documented approach, there being no single API call for
  it. `calendar_delete_event` shares `calendar_create_event`/`calendar_update_event`'s auto-accept
  rule set (`i_am_organizer`, `no_external_attendees`, `personal_calendar`). `calendar_create_event`
  always sends an explicit time zone for a recurring event even when `start_time`/`end_time` already
  carry their own UTC offset — the Calendar API rejects a recurring event that omits one ("Missing
  time zone definition for start time"), caught by `qa_fixture_recorder.py --lifecycle` against the
  real API before this shipped. `calendar_delete_event`'s write card names its own effect, like
  every other write card: the event goes for everyone, cannot be restored from PrivacyFence, and
  its attendees may be told it was cancelled — the "Applies to" row above it already says how much
  of a recurring series that covers. See issue #415.
- Approval binder, Phase 1: `/approvals` now groups pending, batchable approvals by
  `(connector, operation)` with a per-group and page-level select-all, and **Deny selected**
  clears a whole group of unwanted requests in one action (client-side over the existing per-id
  decide endpoint — no new server-side batch path yet). A confirmation/selection dialog, or a card
  a PII match forces a second confirmation on, is never offered a checkbox — `PendingApproval.
  is_batchable()`/`blocked_reason()` classify every kind explicitly, with a coverage test that
  fails the moment a new kind isn't classified either way. Each row also gets an inline "Details"
  disclosure, fetched from a new read-only `GET /api/approvals/{id}/preview` fragment (the same
  metadata-only `preview` dict already stamped onto every approval at registration) — never an
  `<iframe>` onto the real card document, which would mean weakening the card's own
  `frame-ancestors 'none'` for cosmetics. Selection lives in the page's own JS state and survives
  the list's live SSE re-renders. Approving still opens the full card; there is still no bulk
  Allow.
- Approval binder, Phase 2: a new `POST /api/approvals/batch/decide` endpoint approves or denies a
  selected batch in one request (`{items: [{id, result}], csrf}`, `result` one of `accept`/`deny` —
  no `accept_all`, which still needs its own scoped rule-creation confirmation). Each item resolves
  independently and the response reports one outcome per item (`applied` / `already_decided` /
  `unknown` / `not_batchable`) at HTTP 200 — a partial outcome (a rule elsewhere already resolved
  one of the selected items) is normal, never silent. Every decision is still authorized against
  `current_principal()`, unchanged from the single-decide endpoint: another principal's id reads as
  `unknown`, never "exists but forbidden". Every applied decision is still audited individually,
  now additionally stamped `decided_via: "binder"` with a server-minted `batch_id`, so a reviewer
  can tell which audit entries a single binder submission released. No passkey step-up on this
  endpoint yet — that lands with the batch's own bound assertion in the next phase. The
  decide-time WebAuthn step-up sequence duplicated across `web/routes_approvals.py`, `web/
  routes_org_approvals.py` and `web/routes_settings.py` is now one shared helper (`web/
  step_up_decide.py`) all three call, behavior-preserving — the batch endpoint would otherwise have
  been a fourth copy.
- Approval binder, Phase 3: an **Approve selected** button on `/approvals` submits a batch
  approval, gated on one WebAuthn passkey assertion bound to the exact selected set
  (`webauthn_stepup.batch_decision_fingerprint`) rather than one prompt per item. Submitting with
  no assertion gets a `428` carrying a fresh challenge and a server-minted `batch_id`; resubmitting
  the identical items plus that `batch_id` and the completed assertion releases the whole batch in
  one request. The fingerprint binds the *entire* submitted set, deny items included — an assertion
  obtained for one selection can't be replayed to authorize a larger, smaller, or differently-decided
  one, and it's single-use, so replaying it after release also fails. Only an approving item that
  actually needs step-up (a write, or, in the wider scope, a PII-flagged read) triggers the
  ceremony at all — a deny-only batch never prompts. `step_up.require_passkey` fails the *whole*
  batch closed (a `403` naming `/security`, nothing applied) exactly as it already does for a
  single decision; with it off and nothing enrolled, the batch is let through unguarded, the same
  evadable behavior the single-decide endpoint already has. A new `step_up.batch` setting
  (`single_assertion`, the default, or `per_item`) lets an install refuse single-assertion batching
  entirely instead — with it set, a batch containing anything that needs step-up is rejected
  outright, nothing applied, and those items have to be decided one at a time from their own card.
  The submit button itself names the selected set's composition ("Approve 12 · 9 reads, 3 writes")
  so an unintended write can't hide inside a read-shaped batch. No IdP re-authentication fallback
  for the batch endpoint even in org mode, unlike its single-decision endpoint — this is a
  page-level ceremony, the same shape `web/routes_settings.py`'s sensitive actions already use, and
  that one has never offered an IdP link either.
- Approval binder, Phase 4: a gated call no longer stalls the previous three phases' batch UI empty.
  Previously, an agent issuing tool calls one at a time blocked the full 30-second hold window on
  the first call, relayed one link, and wasn't due to try a second call until a human had already
  decided the first — the one-at-a-time flow, with extra steps. Once a principal already has one
  unfinalized approval outstanding, a later gated call's own hold window now collapses to zero
  instead (`web.approvals.adaptive_hold`, on by default): it returns `approval_pending`
  immediately, so an agent can keep issuing independently-ready gated calls instead of stalling on
  each in turn. The `approval_pending` result also gains `pending_count` (this principal's own
  approvals outstanding, this one included) and `binder_url`; past one, its message points at
  `/approvals` instead of the one card's own link and asks for every outstanding id to be
  collected into a single `privacyfence_await_approval` call rather than relayed and awaited one
  at a time — `privacyfence_await_approval`'s own tool description now says the same thing.

### Changed

- The documentation sweep [ADR 0003](docs/adr/0003-separated-installs-only.md) decision 7 started
  is re-run now that the hedges it removed have been replaced by shipped guarantees rather than
  intended ones, and now that the policy v2 redesign has merged back. Corrected, against the
  source in each case: `platform-support.md` said installing the `.deb` "does not turn any of this
  on" and that a package install "never runs" privilege separation, which `debian/postinst` has
  done unconditionally, and fatally on failure, since decision 5; `README.md` called separation
  "on by default" on macOS and Windows where it is mandatory, said a declined macOS admin prompt
  "won't ask again" where decision 6 retired that marker and now asks at every start, and said
  `disable` was simply "reversible" without noting that a packaged install then refuses to serve;
  `TECHNICAL_REFERENCE.md` described the Windows layout as what happens when an install "has opted
  into" separation, and described the two deprecated MCP aliases as reading and writing the v1
  `auto_accept_rules`/`auto_accept_grants` sections, which nothing has done since P9 (only their
  *request* shape is v1 — both go to the v2 section now); `approval-list-ui-ux.md` gave the wrong
  reason for `/security` not being in local mode's nav (it is mounted there, just not in the nav);
  and `coding-and-testing-guidelines.md`, `connector-qa-testing.md` and
  `claude-knowledge-boundary.md` still listed resource grants as a thing a test or a review has to
  account for. `scripts/build_org_bundle.py --help` still advertised `writes` as the default
  step-up scope, the last place in the repo asserting the pre-4.2 default.
- `TECHNICAL_REFERENCE.md` regains the "Web surfaces (`/approvals`, `/settings`)" section, which
  documents `web.mcp.enabled`, `web.settings.enabled`/`allow_quit`, `GET /settings/connectors`, the
  shared shell and SSE channel, and the settings dispatcher's allowlist. It was a subsection of
  "Auto-accept grants" for historical reasons only, and went out with that section when P6 rewrote
  the auto-accept chapter — taking the only description of those config keys with it. Restored at
  the top level where it belongs, with the bespoke-route classification the self-approval review's
  Phase 3 added folded in.
- `docs/README.md`'s architecture-decision index, which stopped at ADR 0002, now lists ADR 0003,
  0004 and 0005.
- **The MCP server now runs on the official Python SDK's 2.x API** (`mcp>=2.2,<3.0`, up from
  `mcp>=1.28,<2.0`). A deliberate migration rather than a widened range: mcp 2.0 rewrote the
  low-level server surface `/mcp` is built on, so the old pin could not simply be raised.
  Handlers are registered as constructor arguments instead of decorators and receive a
  per-request context, the per-session `lifespan` this daemon keyed its unattended-session and
  deduplication state by is now entered once per session *manager*, and result/tool models
  renamed their fields to snake_case. `/mcp` behaves the same on the wire — the same tools, the
  same `initialize` instructions, the same `tools/list_changed` notification when connectors
  change, the same tool-level error result (rather than a protocol error) for a failed call,
  which 2.0 would otherwise have replaced with a generic "Error executing tool" message. Each
  Streamable HTTP session is now identified by the transport's own `Mcp-Session-Id` rather than
  an id minted by the server's lifespan, and its unattended-session state is released when the
  session ends, exactly as before. The organization-mode authorization server explicitly refuses
  SEP-990 identity assertions (the RFC 7523 `jwt-bearer` grant) that 2.x added to its provider
  interface: in org mode a human authenticates at the identity provider through PrivacyFence's
  own `/authorize`, which is what every downstream gate, audit entry and approval is scoped to.
  `requirements/*.lock.txt` are regenerated accordingly, including mcp 2.x's new transitive
  dependencies (`mcp-types`, `httpx2`, `httpcore2`, `truststore`), all hash-pinned. See
  issue #250.

- **macOS ships one download, and it installs through the installer.** The DMG now carries
  `PrivacyFence.pkg` and `PrivacyFence.mcpb` side by side and nothing else — no
  `PrivacyFenceApp.app` to drag out, no `/Applications` symlink. Mount it, double-click the
  installer, then double-click the extension. The `.pkg` (#428 D2) is no longer published as a
  separate artifact at all: not on the GitHub Release, not in the R2 release archive, and not as a
  second macOS card on [privacyfence.eu/download](https://privacyfence.eu/download/) — releasing
  the DMG releases it.

  Two things this fixes. The installer's own conclusion screen has always told the user to open the
  `.mcpb` "next to this installer", which was untrue for anyone who downloaded the standalone
  `.pkg`: there was no `.mcpb` next to it. It is true now, and the wording says where to look.
  And dragging the app bundle out of the old DMG was a second install path that skipped the
  installer entirely, leaving privilege separation (#428 D1/D2) to the daemon's own admin-password
  prompt at some later, unrelated moment instead of the install the user was already answering a
  password for. That prompt still exists for an install that bypassed the installer — a bundle
  copied off another machine, a source run — but it is no longer where a download leads.

  Packaging mechanics: `scripts/build_dmg.sh` now calls `scripts/build_pkg.sh` itself (the `.pkg`
  has to exist before the image that carries it), so `build.yml` has one macOS build step rather
  than two, and passes the "Developer ID Installer" identity as `SIGN_IDENTITY_INSTALLER` rather
  than as a second, differently-scoped `SIGN_IDENTITY`. `scripts/r2_release.py` drops the
  `macos-arm64-pkg` artifact id along with its "optional installer" carve-out: all three installers
  it still knows (DMG, `-setup.exe`, `.deb`) are mandatory for a release to reach `latest`.
- Documented that upgrading PrivacyFence on macOS is just re-running `PrivacyFence.pkg` — the
  installer restarts the daemon on the new build itself, so there's no need to quit anything
  first. (`README.md`, `docs/TECHNICAL_REFERENCE.md`)

### Fixed

- **The Windows installer's privilege-separation step no longer depends on PowerShell module
  autoload working.** `scripts/windows_privilege_separation.ps1` calls `Get-Acl` throughout, and
  `installer/privacyfence.iss` runs it with `-NoProfile` (deliberately, so an administrator
  profile script can't change what runs) — which on some runner images leaves Windows PowerShell
  unable to autoload `Microsoft.PowerShell.Security` for it, failing the whole `enable` step with
  `CommandNotFoundException` before it ever reaches its own checks. The script now imports that
  module explicitly up front instead of relying on autoload. That explicit import turned out to
  have its own failure mode on a runner where autoload had quietly succeeded after all: a second
  `Import-Module` of a module whose type data is already registered throws `FormatXmlUpdateException`
  ("The member ... is already present") instead of doing nothing, which aborted `enable` exactly
  as hard as the missing-module case it was meant to fix. That specific duplicate-registration
  error is now tolerated — anything else Get-Acl's own unavailability would raise still stops the
  script.
- **Org mode's top navigation bar stays put across every page, not just `/approvals`.**
  `/connect`, `/security`, and `/settings` (and `/settings/privacy`) were each their own bare
  document, so following a Connect/Reconnect button, a passkey prompt, or a settings link off
  `/approvals` dropped the header/nav entirely, leaving only a plain centred link or two at the
  bottom of the page as a way back. All four now share `web_shell.wrap()`'s persistent
  header/nav (`web_shell.ORG_NAV_ITEMS`), and the old footer links back to Approvals/
  Connections/Passkeys/Settings are gone — the nav is the one way back now. Local mode's
  `/security` is unaffected: it has no web_shell-wrapped page of its own to be consistent with,
  so it keeps its small, unwrapped document and its own "Back to Connectors" footer link.
- **Approval cards and confirmation dialogs are readable on a phone.** Neither document declared a
  `<meta name="viewport">`, so iOS and Android laid it out in their default ~980px viewport and
  scaled the result down to fit: 13px body text rendered near 5px, Deny and Allow once were roughly
  36×13 device pixels side by side, and the `@media (max-width: 700px)` rules written to prevent
  exactly that never matched, because the viewport reported 980 regardless of the device. Both
  documents now declare a device-width viewport, and the phone-width rules they already carried are
  joined by the ones that layout needs to hold up: the heading wraps instead of overflowing
  horizontally at 25px, key/value rows stack rather than competing for one line, and Deny/Allow once
  become two equal 48px targets with always-allow a quiet link below them rather than a third
  control in the thumb zone. Nothing changes above the breakpoint, or in the native window, whose
  frame already sized itself to the document.
- **Detected PII is marked where it actually appears.** The card named the matched categories
  ("IBAN · National ID · Financial figures") and left the reviewer to find them by eye in a
  multi-message thread — the work the card exists to have already done. Matches are now highlighted
  in the preview pane itself, in the same tints as the category tags, so the tags read as a legend.
  Nothing extra is disclosed: the text is already the contents of the pane, the detector returns
  positions rather than matched substrings, marking is scoped to the categories the card already
  names, and a card with no PII section does no scanning at all.
- **Write cards say what approving them actually does.** A read card ends with "What will be
  provided to Claude"; a write card showed the payload and Claude's stated reason and nothing that
  named the consequence — the difference between approving a payload and approving an outcome, and
  it matters most where the payload looks harmless. "Add Gmail Label" and "Send Slack Message"
  present almost identically and only one of them is irreversible. Every write card now ends its
  action section with one plain sentence: "A label is added. Nothing is sent, moved or deleted." /
  "The message is posted and cannot be unsent." A new test fails the build if a tool reaches the
  write gate without one.
- **The card's section numbers are gone; the labels stay.** Which sections render varies by tool and
  direction, so the numbers only ever counted what happened to be on that one card — "03" was the
  PII gate on one and the disclosure list on the next, which is exactly what a reviewer seeing many
  of them cannot learn. Ordering is unchanged and still deliberate: the risk card renders before the
  disclosure list, never one scroll away from being missed.
- **Org mode's approvals page has a shell.** It was a bare document — design tokens, one body font
  rule, the list, and a centred footer of three links that nothing styled, so they rendered
  browser-default blue against a warm grey palette. No header, no brand, no nav, no favicon, and on
  a phone no navigation at all; local mode's identical list had all of it. Both modes now render
  through the same shell, with the nav set (Approvals / Connections / Passkeys / Settings) and the
  signed-in principal passed in per mode — org mode's whole authorization model is per-principal and
  the page never said whose queue was on screen. The shell also gained a link colour for ordinary
  `<a>` elements in page content, which nothing had styled before.
  Org mode deliberately renders **no** live indicator: its app mounts no `GET /api/state/stream`, so
  an indicator there would either claim a liveness that doesn't exist or sit permanently on a
  connection error. Tier-0/1 notifications, which ride the same stream, are off with it.
- **The approvals page explains a first run instead of claiming it is watching.** First run and
  steady state shared one empty state, written for steady state: "Nothing is waiting. / PrivacyFence
  is watching." On an install where no connector is authenticated that is misleading in both halves
  — nothing is waiting because nothing *can* wait, and nothing is being watched. That case now gets
  its own copy ("Nothing is governed yet."), explaining what PrivacyFence does and linking to
  `/settings/connectors`, reusing the wording of the settings page's own welcome banner. The
  steady-state copy is unchanged, and is what still shows whenever the answer can't be determined.
- **Connector icons no longer disappear after the first live update.** The server-rendered first
  paint drew each row's real brand icon, while the SSE re-render had no icon in its payload and
  always drew the letter-badge fallback — so within one poll interval every row silently degraded,
  on the page that most needs to look trustworthy. Each connector's icon is now a single CSS rule in
  the page's own stylesheet, which both render paths reach by class name, so a live-updated row
  draws exactly what the first paint did. Because the image data now appears once per *connector*
  rather than once per *row*, this also makes the page substantially smaller: a ten-row list over
  two connectors went from ~449KB to ~195KB. A connector with nothing pending when the page loaded
  has no rule and still falls back to the letter badge until the next full load.
- **An approvals row names what the request is about.** The row's title was `tool_name` and its
  second line was connector + the raw MCP tool id + age, so the row said `Read Gmail message` /
  `Gmail · gmail_get_thread · 2m ago` and never named the thread, document, event or contact being
  touched. `summary` — the field that does name it — was only a *fallback* title, and `tool_name` is
  always populated, so a normal row never reached it. The summary is now the title, the tool name
  moves to the meta line above it, and the raw tool id moves into the **Details** disclosure with
  the rest of the metadata preview. Rows with no summary (a bare confirm/choice dialog) still fall
  back to the tool name.
- **Read and write are visible on the row.** The card commits hard to the distinction — a pill in
  its header and a coloured rail down the window edge — while the row showed neither, though
  `gate_kind` was already in the row payload and already drove the **Approve selected** button's
  reads/writes count. Rows now carry the same pill, in the same token pairs as the card, and the
  page heading names the queue's composition ("4 approvals pending · 3 reads · 1 write"). That
  heading also now follows the live list: it sits outside the re-rendered region, so it previously
  kept whatever count the first paint had for as long as the page stayed open.
- **Approve selected is no longer styled as loudly as Review.** Both were filled
  `var(--color-accent)`, which made select-all-plus-one-click — the least-informed action available,
  taken off one-line summaries — as prominent as the control that opens disclosure. It is now an
  outline; Review keeps the fill. The composition label on it is unchanged, since that part is the
  guard rather than the problem.
- **The approvals list is usable on a phone.** `.pf-approval-actions` is `flex-shrink: 0` around
  three buttons while `.pf-approval-main` is `flex: 1; min-width: 0`, so the row's own `flex-wrap`
  never engaged — the text column shrank to roughly 25px at 393px instead, truncating the title
  after two or three characters and taking the connector/age line with it. Below 560px the row now
  stacks into identity on top and a full-width action strip underneath, row controls and selection
  checkboxes are a 44px target rather than ~30px and ~13px, and the toolbar's select-all and two
  batch actions stop competing for one line. **Deny** also moves to the far end of the action
  cluster, after **Review**, rather than sitting one 8px gap from it: denying resolves an approval
  outright and there is no undo path anywhere in the flow. That reorder is source order in both the
  server-rendered and the live-re-rendered row, so focus order and visual order still agree.
- **Quitting from the settings page no longer truncates its own response.** `/api/settings/quit_app`
  signalled the daemon's shutdown *before* returning, so the process could be torn down while its
  21-byte confirmation was still being written and the client saw `peer closed connection without
  sending complete message body` instead. Shutdown now runs as a background task, after the response
  body reaches the socket. This also removes an intermittent CI failure in
  `tests/system/test_local_mode_system.py`.
- **A refused companion-channel connection now actually receives its refusal.** On a
  privilege-separated install, `web/control_channel.py`'s peer check wrote `ERROR ...` and closed
  without reading the request — and closing a socket whose receive queue still holds unread data
  resets the connection, so the refused peer's own `send()` failed with `EPIPE` before it could read
  that line. `request_open_url()`'s caller saw a broken pipe rather than the diagnostic explaining
  why it was refused. The request is now drained before the close. This also removes an intermittent
  CI failure in `tests/unit/web/test_control_channel.py`.
- **`/security`'s "Back to connections" link no longer 404s in local mode.** It was hardcoded to
  `/connect`, org mode's own per-principal connector-authorization page (`web/routes_connect.py`) —
  a route local mode never mounts. `web/routes_security.py`'s `build_routes` now takes a `back_link`
  `(href, label)` pair (defaulting to `/connect`, org mode's existing behavior); local mode's own
  `web/server.py` wiring passes `/settings/connectors`, that mode's actual Connectors tab.

- An approval that resolved without a human clicking a button — its pending TTL lapsing
  (`pop_expired_events()`), or an auto-accept rule appearing while it was still waiting
  (`reevaluate_all()`) — no longer leaks the worker thread that was blocked showing its card.
  `approvals.PendingApproval.finalize()`/`pop_expired_events()` used to set only the
  approval-level `finalize_event`, never the UI-step `event` that `web_prompt.block_on_card`
  actually blocks on (only a human's decision, via `answer()`, ever set that one) — so the
  `gate.py` popup-executor worker driving that card's interaction never returned. Eight such
  approvals (the executor's worker count) and the daemon could no longer render any approval
  card at all, without a restart. Both paths now wake the UI step too; the interaction's own
  eventual `finalize()` call is a harmless no-op once the real outcome is already recorded.
- `GET /approvals/{id}` no longer 500s for a genuinely pending approval whose card hasn't been
  rendered yet. Card HTML is only built on `gate.py`'s dedicated popup executor (`build_card_html`
  runs from inside `show_popup`/`show_read_popup`, on that worker thread); once every worker is
  occupied showing an earlier card, a newly registered approval is listed and decidable but its
  `card.html` is still `""`, which crashed `_inject_shim`'s `html.index("</head>")`. The card page
  now serves a "preparing this request" placeholder that auto-refreshes instead, in both local
  mode (`web/routes_approvals.py`) and org mode (`web/routes_org_approvals.py`).
- `gate.py`'s dedicated popup executor (`_popup_executor`) is now sized against
  `approvals.DEFAULT_MAX_PENDING` (and, once the daemon starts, against
  `settings.yaml`'s own `web.approvals.max_pending` override, via the new
  `gate.configure_popup_executor()`) instead of a literal 8 workers. The "preparing this
  request" placeholder above covered the crash a worker-starved approval used to cause, but
  not the underlying stall: past the executor's worker count, a card's HTML was never built at
  all until an earlier one was decided, however many approvals the registry was otherwise
  willing to hold pending. The pool and the registry's own cap now stay tied together, so a
  future change to one can't silently reintroduce the gap between them.
- `approvals.PendingApproval` now carries the `preview` dict `gated_call()` passes to
  `show_popup()`/`show_read_popup()`, stamped at registration time rather than left for
  `build_card_html` to derive later on a `_popup_executor` worker. `preview` stays
  metadata-only by the same contract that already governs every card (`docs/coding-and-testing-
  guidelines.md` §1.5) — this only moves *when* it's known, not what it contains — and lets a
  future consumer (a read-only summary of what's pending) disclose without waiting on that
  worker at all. No behavior change on its own.
- Org mode: restarting the daemon no longer forces every connected MCP client through a full
  browser sign-in. The OAuth refresh tokens `/mcp` clients hold are now persisted across a
  restart, so the ordinary silent-refresh path survives one and a client re-authenticates with
  nobody present. Previously every token store was in-process only: a restart emptied them, the
  refresh path was unavailable along with everything else, and the client had to redo the whole
  `authorize → IdP redirect → sign-in → code exchange` round trip. For a human at a browser that
  was an annoyance; for a scheduled or background tool call it was a dead end, because there is
  nobody there to complete a redirect. Each record is sealed under a key derived from the refresh
  token itself rather than one the daemon keeps, so the file is inert without a token that was
  already valid — encrypting under a daemon-held key would have moved the secret rather than
  protected it. Access tokens (one hour, re-minted by the refresh) and browser sessions (a human
  is present by definition) are still deliberately in-memory only, and every revocation path —
  logout, `/revoke`, rotation, the 30-day chain cap — clears the persisted record too. See issue
  #402.
- A client holding the session id of a Streamable HTTP session that no longer exists — after a
  daemon restart, or an eviction — can now recover instead of being refused for the life of its
  own process. `/mcp` answered any request naming an unknown session with `404 Session not
  found`, which is correct by the spec and fatal in practice: neither official MCP client
  transport clears its stored session id on a 404, so it kept stamping the dead id on everything
  it sent, `initialize` included, and every one of those was refused on account of the id rather
  than judged on its own merits. An `initialize` that arrives carrying an unknown session id now
  opens a fresh session. Requests that genuinely need the session they name (a GET reopening an
  SSE stream, a DELETE, any non-`initialize` POST) still get today's 404. The bundled `.mcpb`
  shim retries the same frame once without the stale id, so a shim newer than the daemon it talks
  to recovers as well. See issue #402.
- The PyPI project page is no longer bare. `pyproject.toml` now declares `[project.urls]`
  (Homepage, Download, Documentation, Source, Changelog, Issues, Security) and `classifiers`, so
  the sidebar on `pypi.org/project/privacyfence/` links back to the site and repo and the project
  is classified (Development Status, License, Operating System, Intended Audience, Topic) rather
  than surfacing in no browse facet at all. README.md — which is the PyPI long description — had
  30 relative doc links and 4 relative screenshot `<img>`s that only resolve on GitHub; those are
  now absolute (`github.com/.../blob/main/...` for docs, `raw.githubusercontent.com/.../main/...`
  for images), and the three `../../releases` download pointers now point at
  `privacyfence.eu/download/`, the canonical download surface. See issue #370.
- `apt remove` on a Linux install that privilege separation (auto-enabled by `postinst`, issue
  #428 D1) turned on no longer strands it. `debian/prerm` now runs
  `privacyfence-privilege-separation disable` on a real `remove` — before dpkg deletes the binary
  that command needs — so the system unit is stopped and removed and the migrated data, including
  live connector OAuth tokens and the audit log, moves back under `~/.privacyfence` instead of
  being left behind in a `0700` directory the user can no longer read, owned by an account whose
  only undo tool was just uninstalled. The operation is best-effort and never runs on a plain
  upgrade, which must leave a separated install's data and account in place — it just gets briefly
  stopped and restarted there too, see below.
- A separated install's daemon (`privacyfence-daemon.service`, a packaged PyInstaller onedir
  build running straight out of `/opt/privacyfence`) no longer risks crashing partway through a
  `.deb` upgrade. dpkg unpacks the new version's files over that same directory before `postinst`
  gets a chance to stop and restart the unit, so a shared library the still-running old process
  lazily loads could vanish out from under it mid-upgrade. `debian/prerm` now stops
  `privacyfence-daemon.service` first, on `upgrade`; `postinst`'s `enable --auto`, which already
  runs on every upgrade (issue #428 D1), starts it again once the new files are in place, so the
  daemon never ends up left down. A no-op, as before, on an unseparated install, which has no such
  unit.
- Issue #428 B8: `debian/postinst`'s header comment no longer claims installing the `.deb` never
  starts the daemon. That was true before D1 but not after: `enable --auto`, right below it, now
  starts `privacyfence-daemon.service` immediately (`systemctl enable --now`) whenever it can
  safely tell who owns the install — the comment now says so instead of asserting the opposite
  unconditionally. `test_deb_autostart_activates_daemon_via_real_login_session` had the same bug
  in test form: its "install must never start the daemon" assertion checked the daemon's pre-D1
  socket path under `~/.privacyfence`, which privilege separation moves out from under it, so the
  assertion could never fail regardless of what actually happened — fixed as part of splitting
  that test into separated/unseparated cases (issue #428 B7).
- Issue #428 B14: two admins saving install-wide privacy/PII policy from `/settings/privacy` at
  nearly the same moment no longer race to last-write-wins on `settings.yaml`.
  `org_install_policy.apply_change`'s read-modify-write-and-adopt sequence is now serialized by a
  module-level lock, so the second admin's save always starts from a `settings` that already
  reflects the first's rather than overwriting it as if it had never happened. `docs/
  org-mode-setup-guide.md` also no longer tells operators they can freely hand-edit `settings.yaml`
  between browser saves: `apply_change` rewrites the whole file from its own in-memory copy, so any
  hand edit made since the daemon last loaded the file — including comments — is silently discarded
  the next time an admin saves from the browser, restarted or not.
- Issue #428 B17: `linux-graphical-session.yml`'s path triggers never gained
  `scripts/linux_privilege_separation.sh` or `installer/linux/**`, the way `windows-graphical-
  session.yml` gained its own `.ps1` when B5c landed. A change to the Linux privilege-separation
  script or the unit templates it renders is exactly the kind of change most likely to break
  Linux autostart, and it now re-runs the only test that exercises it instead of waiting for the
  next `main` push that happens to touch something else on the existing path list, or the weekly
  schedule.
- B24 of the 4.1.0 action plan: `sudo scripts/linux_privilege_separation.sh enable` (and D1's
  auto-enable) actually stops the daemon's own XDG autostart entry from autostarting now.
  `stop_legacy_autostart()` only ever renamed `/etc/xdg/autostart/privacyfence.desktop` to
  `....desktop.disabled`, on the assumption that XDG autostart only reads `*.desktop` files —
  `systemd-xdg-autostart-generator` does not filter the autostart directories by filename, and
  turned the renamed file into a unit under `xdg-desktop-autostart.target` just the same, starting
  a second daemon in the logged-in user's own session at every login. It failed closed rather than
  doing damage (`check_runtime_identity` already refuses to run as the wrong account on a
  separated install), but the disable mechanism did not do what its own comment claimed, and
  `status`'s `STILL AUTOSTARTS` check — which only ever looked at the original, un-renamed path —
  reported no problem. The entry is now also marked `Hidden=true`, the key
  `systemd-xdg-autostart-generator` (and every other XDG-autostart reader) actually honors to skip
  a file without removing it; `disable` strips it back out when restoring the entry, and `status`
  now checks the renamed file for it too. An already-separated install upgrading past this fix
  self-heals the next time `enable --auto` runs (`debian/postinst`, on every install and upgrade),
  with no separate migration needed.
- B28 of the 4.1.0 action plan: the approval binder's `decided_via` and `batch_id` fields (Phase 2,
  schema v3) are now included in the audit log's XLSX export. The row builder wrote nineteen
  columns and neither field was among them, so a compliance reviewer working from the exported
  workbook had no way to tell which decisions were released together under one passkey assertion —
  that information existed only in the underlying JSONL, never in the artifact an auditor is
  actually handed. `batch_id` is routed through the same formula-injection guard (`_excel_literal`)
  already applied to the export's other free-text columns.
- B26 of the 4.1.0 action plan: `StepUpChallengeStore` now sweeps expired entries on every `put()`,
  closing an unbounded-growth path in the approval binder's batch step-up flow. Its key space was
  safe to leave unbounded only while it was `(principal_id, approval_id)` — `approval_id`s are
  themselves bounded by `max_pending` — but the binder's batch decide endpoint keys its own
  challenges on `f"batch:{batch_id}"`, and `batch_id` is read straight from the request body: a
  session holding at least one real pending approval could mint an unbounded number of live
  `StepUpChallengeStore` entries, each also costing a full `begin_assertion` call, just by resending
  a fresh `batch_id` and never completing the ceremony. Not a privilege escalation, but a
  slow, unbounded resource leak with a client-controlled multiplier.
- B27 of the 4.1.0 action plan: the approval binder's `batch_id` is documented (`audit_log.py`) as
  server-minted, but `POST /api/approvals/batch/decide` (and its org-mode counterpart) accepted any
  non-empty string the client sent verbatim and stamped it straight into the audit entry — the field
  the provenance guarantee rests on was, in the one case that mattered, whatever the caller chose. A
  caller could stamp unrelated decisions with the same `batch_id`, or replay one from a genuine
  passkey assertion, and make the audit trail read as though one human action authorized them; the
  WebAuthn authorization itself was unaffected (the fingerprint binds the decided set and is
  recomputed server-side), only the grouping claim in the record. A resubmitted `batch_id` is now
  kept only when the WebAuthn challenge-store lookup inside `verify_step_up()` proves it names a live
  challenge this server began; every other path — no step-up required for the batch, or the
  no-credential-enrolled/`require_passkey`-off fall-through — mints a fresh one instead of trusting
  the request body.
- Org mode's `/settings` page had no way to add an auto-accept rule at all — #400's first cut
  (`web/routes_org_settings.py`) only ever wired up viewing and *removing* a rule row, even though
  `auto_accept.add_auto_accept_rule()` and local mode's own desktop picker already supported it.
  A principal could see their configured rules and delete them, but the only way to add a new one
  was a hand-edited `settings.yaml`. A new "Add a rule" form on the page (one `<select>`, grouped
  by operation, listing every `(operation, rule type)` pair `RULES_BY_OPERATION` allows, plus a
  value field) posts to a new `POST /api/settings/rules/add` route, scoped to
  `current_principal()` exactly like the existing remove routes. `add_rule_row` moves from
  `org_settings_scope.PER_PRINCIPAL_ACTIONS_UNROUTED` to `PER_PRINCIPAL_ACTIONS` now that a route
  actually consumes it (see that module's docstring on why the two are kept apart).
- Org mode: `/connect` ("Connect your accounts") had no way back to the rest of the web UI —
  `/approvals`, `/security`, and `/settings` all link to it, and `/settings`/`/approvals` link back
  to each other, but `/connect` itself only offered a sign-out button. It now carries the same
  Approvals/Passkeys/Settings footer the approvals page uses, so a principal who lands there (from
  a first sign-in, or from `/security`'s own "Back to connections" link) isn't stuck without a way
  back short of editing the URL.
- **macOS: a failed daemon launch no longer kills the `.mcpb` shim itself.** `mcpb/shim/src/
  daemon.ts`'s `ensureDaemonRunning()` spawned `privacyfence-app` with no `error` listener on the
  child process; a spawn failure (`ENOENT` for a binary a Finder "upgrade" left missing or
  partially copied — see privacyfence/privacyfence#431 — or `EACCES`/`ENOEXEC` for a corrupted or
  quarantined one) emitted an unhandled `error` event, which Node rethrows as an uncaught exception
  and terminates the whole shim process immediately. That happened before `waitForConnectable`'s
  timeout, and before `waitForDaemonPatiently`'s never-give-up retry loop (built for exactly this
  kind of slow/flaky start) ever ran — so a companion app that failed to launch, whether right after
  an interrupted upgrade or after the daemon had previously crashed and left the install in a bad
  state, looked to Claude Desktop like the whole MCP connection dying with no diagnostic, rather
  than the "did not start in time" message the working retry path already produces for a merely
  slow one. The child's `error` event is now handled (logged, not rethrown), so a bad spawn falls
  through to the same timeout/retry machinery a slow one already takes.
- **The Windows installer's Finish page could fail with "Internal error: CallSpawnServer: Unexpected
  response: $0" after a real install had already fully succeeded.** The two Finish-page `[Run]`
  entries that open the bundled `.mcpb` (or show it in File Explorer when Claude Desktop has no
  `.mcpb` association) relied on `postinstall`'s default `runasoriginaluser` behavior — and because
  `PrivilegesRequired=admin` means Setup always runs elevated, that makes Setup spawn a helper
  process under the original, pre-UAC-prompt user's token to open the file non-elevated. On a real
  install that spawn failed outright instead of falling back, well after the files, privilege
  separation, service and companion task had already been provisioned — an alarming dialog over a
  step that was purely a convenience. Both entries now carry `runascurrentuser`, which skips that
  fragile path and opens the file with Setup's own already-elevated token instead.
- **The Windows installer refused to separate a completely ordinary install under `%ProgramFiles%`.**
  `Assert-ImageProtected` (`scripts/windows_privilege_separation.ps1`) and its daemon-startup
  counterpart `windows_acl.image_problems()` treat any write grant on the install directory as a
  hole an AI agent could use to run code as the service account — correct for a real one, but
  `%ProgramFiles%` is owned by, and inherits a full-control grant to, `NT SERVICE\TrustedInstaller`
  by default; that grant is *what* makes `%ProgramFiles%` write-protected from an ordinary
  Administrator token, not an instance of the weakness the check exists to catch. Neither check's
  trusted-identity list included it, so every install into the location the installer itself offers
  — and the failure dialog then told the user to keep — failed with "PrivacyFence could not set up
  privilege separation" naming `NT SERVICE\TrustedInstaller` as the writer. TrustedInstaller is now
  trusted alongside `SYSTEM`/`Administrators` in both the `.ps1`'s `Test-TrustedIdentity` and
  `windows_acl.TRUSTED_TRUSTEES`.
- **The packaged-artifact smoke tests now exercise the install a user actually gets, so a release
  build can pass again.** Three consecutive pre-release tags (`v4.1.0b1`/`b2`/`b3`) were lost to
  these tests being behind the product on three separate counts, each one hidden until the one in
  front of it was fixed. They now stand in for the companion to mint a session PrivacyFence can
  attribute to a person (`MINT COMPANION`, the attested shape the self-approval review's Phase 2
  made a precondition for confirming an auto-accept rule), and they enroll a passkey through the
  real `/security` routes before approving anything — which is what a fresh DMG/`.pkg`/`.deb`
  install has demanded since `step_up.require_passkey` started defaulting on for packaged builds.
  The macOS browser scenario does both through a real Chromium with a virtual authenticator, so the
  registration and assertion ceremonies are now covered end to end against the packaged binary
  rather than only in unit tests. No product behaviour changes: the gates were right, the tests
  were asserting the behaviour that preceded them.
- **The Windows packaged-artifact tests were asserting a lifecycle the product no longer allows.**
  Two of them installed, undid the installer's own privilege separation, and drove a packaged daemon
  against an isolated `%LOCALAPPDATA%`. ADR 0003 decision 6 ended that: a packaged daemon that finds
  itself unseparated auto-enables separation and otherwise refuses to serve, deliberately with no
  developer override. While the Windows `enable` was broken the auto-enable always failed and those
  tests kept working by accident; once it started succeeding it re-separated the machine mid-test and
  the spawned daemon collided with the real service over the control channel's named pipe. Both now
  run against the real service the installer starts, like the `.deb` and `.pkg` modules already did.
  Their approval round trip is *not* reproduced there and is left as follow-up: the control channel's
  pipe is ACL'd to the service account and `PrivacyFenceUsers`, and Windows puts group membership in
  the logon token, so a CI job — which cannot sign out and back in — cannot open that pipe however
  elevated it is. That half stays covered on the separated path by the Linux and macOS modules.
  The upgrade scenario also sweeps `PrivacyFenceCompanion.exe` before re-running Setup: a separated
  install has a companion running, and RestartManager names it when it cannot close the files an
  upgrade needs to overwrite — which no install had ever got far enough to start before. It also
  `sc stop`s the daemon service rather than killing it: the service's own failure actions restart a
  killed one within five seconds, which is less time than Setup spends retrying the `_internal` DLLs
  the daemon holds open.
- **A fresh Windows install could not complete at all.** `privilege-separation.ps1` created its
  `PrivacyFenceUsers` group with an 85-character `-Description`; `New-LocalGroup` validates that
  parameter against a 48-character limit and *fails* rather than truncating, so the separation step
  aborted and — correctly, since an install that cannot separate is not installed — took the whole
  installation with it. Every machine that did not already have the group was affected, from
  `35e263f` (2026-09-16) onwards. It was invisible until now because the `Get-Acl` failure below
  stopped the same script a few lines earlier, so nothing had ever reached this line.
- **A fresh Windows install could not complete, part two.** `Invoke-Enable` wrote the data
  directory's ACLs *before* creating the `PrivacyFence` service — and `sc create obj= "NT
  SERVICE\PrivacyFence"` is what brings that virtual account into existence in the first place.
  Until it exists there is nothing for `icacls` to grant, by name or by SID alike, so it failed with
  *"No mapping between account names and security IDs was done"* (error 1332) on every machine that
  did not already have the service — which is every fresh install. Creating the service is now the
  step before `Set-Layout`, and *starting* it is a separate step after the marker is written, so the
  daemon still never runs until the ACLs that contain it are in place.
- **A fresh Windows install could not complete, part three.** With the ordering above fixed, the
  `sc.exe create` call it unblocked turned out never to have worked either: it passed
  `password=` as an empty string, and Windows PowerShell 5.1 silently *drops* empty arguments on
  their way to a native executable. `sc.exe` therefore read `start=` as the password's value and
  rejected the leftover `auto` with exit 1639. The pair is gone — a virtual service account has no
  password, and omitting the option is how that is said.
- **A fresh Windows install could not complete, part four — and this one only ever failed on a real
  one.** With the empty `password=` gone, the same `sc.exe create` call still died with exit 1639
  and a usage dump, for a reason that had been invisible to every CI run: its `binPath=` value is
  `"<path>" --windows-service`, a single argument with quotes *inside* it, and Windows PowerShell
  5.1's native-argument binder re-quotes such an argument without escaping the quotes already there.
  Where the path has no space — a test runner's scratch directory — the mangled result still parses
  back as one argument and the service is created, so the packaged Windows tests passed. Where it
  does — `C:\Program Files\PrivacyFence`, i.e. every real install — `sc.exe` read `binPath=` as
  `C:\Program` and rejected `Files\PrivacyFence\privacyfence-app.exe --windows-service` as an
  option it had never heard of. The call now builds its own command line and hands it to
  `CreateProcess` verbatim, which is the one spelling that means the same thing under PowerShell 5.1
  and 7; the quoting matters beyond this failure, since the Service Control Manager runs `ImagePath`
  as a command line and an unquoted path with a space in it is the classic service-path hijack. The
  packaged Windows tests now install into a directory whose name has a space in it, so the
  difference between CI and a real install stops being the thing that hides a defect.
- **An unseparated Windows install asked for the same UAC approval every five minutes, and could
  never act on it.** `enforce_separation()`'s backstop (ADR 0003 decision 6) elevates by having
  PowerShell `Start-Process -Verb RunAs` a second PowerShell that runs `privilege-separation.ps1
  enable` — and it passed that inner invocation as an `-ArgumentList` *array*. `Start-Process` joins
  such an array with plain spaces and quotes nothing, so the elevated process received
  `-File C:\Program Files\PrivacyFence\privilege-separation.ps1`, read `C:\Program` as the script
  to run, and exited nonzero — after the user had already approved the prompt. The daemon's own
  autostart task repeats every five minutes, so on the default install location that became a UAC
  prompt returning every five minutes that could not possibly accomplish anything. The inner command
  line is now built with the same quoting the elevated PowerShell parses it back out with, in one
  helper both Windows elevation paths share. Declining still re-asks at the next start, which is
  decision 6's deliberate posture (a decline is an unfinished install, not a setting) — the
  difference is that approving it now works.
- **The Windows installer no longer depends on `Microsoft.PowerShell.Security` being loadable.**
  `privilege-separation.ps1` read ACLs with `Get-Acl`, and on a stock GitHub Actions
  `windows-latest` runner that module refuses to load inside the installer's own
  `powershell -File` invocation — failing the install outright, which is the correct response to a
  separation step that cannot verify its own work but not a correct thing for the step to be unable
  to do. Two previous attempts worked around the module load and were each overtaken by the next
  shape of the same failure. It now reads owners and access rules through the .NET methods on the
  object `Get-Item` already returns, which need no module import at all.
- The `.deb` lifecycle test validated the installed autostart entry by pointing
  `desktop-file-validate` at `privacyfence.desktop.disabled` — the name auto-separation leaves
  behind — which that tool rejects on the filename alone, before reading the contents. It now
  validates a correctly-named copy, so the check tests the file again rather than the rename.

## [4.0.0] — 2026-09-18

PrivacyFence 4.0 moves the entire user interface off macOS-native AppKit and onto a local web
server, ships on Windows and Debian/Ubuntu for the first time, and adds a centrally managed
organization mode. If you are on 3.x, read "Upgrading from 3.x" at the end of this entry before
installing — the menu bar icon you use today no longer exists.

Rolls up every `v4.0.0-alpha*` / `v4.0.0a*` / `v4.0.0b*` pre-release.

### Added

- **Windows support.** A signed Inno Setup installer (`PrivacyFence-<version>-setup.exe`) installs
  to `%ProgramFiles%\PrivacyFence\`, registers a Task Scheduler task so the daemon starts at
  login, and starts it immediately. A repeating time trigger on that task brings the daemon back
  after a crash. The installer also offers to open the bundled `.mcpb` at the end of setup
  (checked by default, alongside "Launch PrivacyFence now"), so Claude Desktop's install prompt
  appears automatically for most users instead of requiring them to locate the file in File
  Explorer first. See issue #407.
- **Debian/Ubuntu support.** A `.deb` package (`sudo apt install ./privacyfence_<version>_amd64.deb`)
  installs to `/opt/privacyfence` and adds an XDG autostart entry, so the daemon starts at the next
  graphical login. Install, remove, purge, and upgrade are exercised by an automated lifecycle test
  on every release build.
- **Organization mode** — a centrally managed deployment where people sign in with your own
  identity provider over OIDC instead of authenticating connectors individually. Each principal
  gets isolated connector credentials, approvals, and audit trail; write approvals can require a
  WebAuthn step-up confirmation; and an application-level authorization allowlist sits on top of
  whatever the IdP already enforces. Organization configuration bundles are Ed25519-signed and
  verified before they are trusted.
- **MCP over Streamable HTTP** at `/mcp`. An MCP client now talks to the daemon over HTTP rather
  than through a local stdio process, which is what makes a shared, centrally hosted deployment
  possible at all.
- **`privacyfence_get_sign_in_link`** — a meta-tool that asks the daemon for a link to the
  approval/settings UI, so you can get into the UI by asking Claude for the link instead of hunting
  for a URL. See "Security" below for its deliberate lack of gating.
- **Approval notifications**, with a configurable detail level, and **deferred approvals** so
  several concurrent requests queue for review instead of blocking each other.
- **Settings on the web** — connector authentication, privacy filter, auto-accept rules, and
  organization configuration are all managed from the browser UI on every platform.
- **`pip install privacyfence`.** Stable releases now publish an sdist and wheel to PyPI (staged
  through TestPyPI first), authenticated with PyPI's Trusted Publisher OIDC rather than a stored
  API token.
- **CycloneDX SBOMs** — one for the Python runtime and one for the Node shim — generated and
  published with every release.
- **A download page and release archive.** `privacyfence.eu/download/` is served by a Cloudflare
  Worker in front of a private R2 bucket that holds every artifact of every release, stable and
  pre-release alike, and counts installer downloads as they are served. Pre-release channels are
  offered there too, so testers need no credential to get a build.
- **Organization-mode file delivery** — inline and staged download paths for attachments in a
  centrally hosted deployment, where the file cannot simply be written to the user's own disk.
- **Audit-log append integrity and centralized forwarding**, so a deployment can verify its log
  has not been rewritten and ship entries to a central collector.
- A new `privacyfence_status` meta-tool: the one tool guaranteed to exist even on a fresh,
  un-onboarded install, so an empty or partial tool list reads as "not set up yet, here's how to
  fix that" instead of "PrivacyFence has nothing to do with this". Reports which connectors are
  authenticated (and, for the rest, whether they were never configured, never authenticated, or
  hit a real error). It never mints a sign-in credential itself: in local mode, when nothing is
  authenticated yet, it tells the model to offer the human a one-time sign-in link and only mint
  one (via `privacyfence_get_sign_in_link`) if they say yes — a bootstrap code is a live
  credential, and minting one because a model decided to check status rather than because a human
  asked is a wider grant than this tool is meant to be. See issue #396.
- The MCP server now returns `instructions` in its `initialize` response, telling the connecting
  client what PrivacyFence is and that an empty or partial tool list means its connectors aren't
  set up yet, not that PrivacyFence has nothing to do with the conversation — and when to call
  `privacyfence_status` to find out more. Previously the `initialize` result carried no
  instructions at all, so a fresh install had no way to explain its own silence. See issue #396.
- `privacyfence_status` and `privacyfence_get_sign_in_link` (which now also accepts `page:
  "connectors"`) hand back a link straight to Settings' Connectors section — a new `GET
  /settings/connectors` route — instead of landing an un-onboarded user on the General page with
  no indication of what to do next. That page also shows a short, dismissible welcome banner
  explaining what PrivacyFence does and the order of setup steps while no connector is
  authenticated yet. See issue #396.
- Authenticating, disabling, or refreshing a connector now pushes a real MCP `tools/list_changed`
  notification to every open Streamable HTTP session, so a client that already connected picks up
  the new tool list without needing to reconnect. See issue #396.
- Python 3.14 is now covered by CI. The `test-python-compat` job's matrix runs the core suite on
  3.11, 3.12 and 3.14 (3.13 is the full `test` job's own version), so the interpreter that is the
  default `python3` on current Ubuntu releases is proven rather than merely implied by
  `requires-python = ">=3.11"`.

### Changed

- **The macOS UI is the same web UI as every other platform now.** There is no menu bar icon any
  more, and no window to open: approvals and settings live in your browser, at the daemon's local
  URL. This is the single most disruptive change for a 3.x user. PrivacyFence no longer has an
  AppKit/PyObjC runtime dependency at all.
- **Versions come from git tags.** `setuptools_scm` derives the version from the tag at build time;
  there is no version string anywhere in the source tree and no version-bump commit. A shallow
  clone with no tag history resolves to a placeholder version rather than a real one.
- Attachment text extraction parses embedded XML with `defusedxml` instead of the standard
  library's `ElementTree` — see "Security" below.
- The project moved to the `privacyfence` GitHub organization, and the contact address is now
  `info@privacyfence.eu`.
- The README's "Install on Windows" steps now say where `PrivacyFence.mcpb` actually lands
  (`%ProgramFiles%\PrivacyFence\`, or `%LOCALAPPDATA%\Programs\PrivacyFence\` for a non-elevated,
  current-user-only install) and how to get there in File Explorer, instead of just saying to
  install it with no path given, for the case where the automatic Finish-page prompt above was
  declined. See issue #407.
- The Windows installer's "open the `.mcpb` after Finish" checkbox (issue #407, above) no longer
  attempts to `ShellExecute` the `.mcpb` when nothing on the machine is registered to open one —
  previously, that left Windows presenting its own "how do you want to open this file?" picker
  instead of anything PrivacyFence-specific. This isn't only a first-run/Claude-Desktop-not-
  installed-yet case: Claude Desktop's own installer doesn't always register the `.mcpb`
  association cleanly on Windows the first time, so the failure was also reported on a machine
  that already had Claude Desktop installed. The installer now checks the registry for a real,
  working `.mcpb` association before deciding what Finish does: if one exists, it opens the
  `.mcpb` exactly as before; otherwise the same checkbox opens File Explorer with the `.mcpb`
  pre-selected instead, so the user always lands somewhere they can act on (double-click once
  Claude Desktop is installed and associated, drag it onto Claude Desktop's Settings → Extensions
  page, or fix the association via Open With) rather than at a dead-end system dialog.
- Every daemon log line now carries the running `privacyfence` version (e.g. `v4.0.1`, or the
  `setuptools_scm` dev form like `v4.0.1.dev3+gabc1234` between tags) right before the log level,
  so a log excerpt is self-describing without having to correlate it against when a build was
  installed. `setup_logging()` in `daemon_main.py` is the one place the format string lives, so
  every logger in the process picks this up.
- The README's Quick start steps for all three local-mode installers (DMG, Windows, `.deb`) now
  say "ask Claude to set up PrivacyFence" instead of "ask Claude for a sign-in link" — the latter
  named a specific tool (`privacyfence_get_sign_in_link`) a user had no way to know about unless
  they'd already read this far; the former matches what a fresh install's own `initialize`
  instructions already tell Claude to do on its own via `privacyfence_status`. The step also now
  says the link lands on Settings' Connectors page rather than Settings in general. See issue #396.
- A pending approval's `message` field, and `privacyfence_await_approval`'s own tool description,
  now explicitly tell the calling agent to relay the approval `url` to the user right away and
  either await or schedule a follow-up check, instead of leaving the agent to sit on a
  `approval_pending` result quietly. PrivacyFence itself was already returning the `url` and a
  poll tool (`privacyfence_await_approval`) alongside every pending approval — this only
  strengthens the in-band instructions an MCP client sees, since a daemon has no way to push a
  notification into a chat turn on its own.
- `privacyfence_get_sign_in_link`'s result text is now a single markdown link (naming the
  10-minute expiry in the link text itself, e.g. "Sign in to PrivacyFence — one-time link, expires
  in 10 minutes") instead of a raw `{"url": ...}` JSON blob, so a client that renders tool text as
  markdown shows something clickable instead of a link a human has to copy out by hand, and the
  expiry stays legible even if only the link text survives into a screenshot or shared transcript.
  `structuredContent` is unchanged.
- Windows installer/executable signing now goes through SSL.com's eSigner CodeSignTool instead of
  a locally imported Authenticode `.pfx`. CA/B Forum's June 2023 key-storage rules mean code-signing
  private keys can no longer be issued as an exportable `.pfx` at all — SSL.com holds this one in
  its eSigner cloud HSM — so `build.yml`'s `build-windows` job and `scripts/build_installer.ps1`'s
  `Invoke-Signing` helper now authenticate to eSigner per signing call (`ESIGNER_USERNAME`/
  `ESIGNER_PASSWORD`/`ESIGNER_CREDENTIAL_ID`/`ESIGNER_TOTP_SECRET`) rather than reading
  `WINDOWS_CERTIFICATE`/`WINDOWS_CERTIFICATE_PWD`. See `docs/platform-support.md`.

### Removed

- **The legacy Node stdio bridge (`bridge/`).** It is replaced by `PrivacyFence.mcpb`, whose shim
  is a thin stdio-to-Streamable-HTTP transport proxy: it carries no tool-schema knowledge of its
  own, so it never needs to be kept in step with the daemon's tool definitions the way the bridge
  did.
- The native macOS menu bar app and its AppKit approval/settings windows, superseded by the web UI
  above.

### Fixed

- `--atlassian-oauth` no longer fails when Atlassian's accessible-resources response splits a single
  site across entries; the callback URL uses the shared grant key.
- Drive API calls catch every exception, not just `HttpError`.
- `drive_download_file`, `gmail_download_attachment`, and `confluence_download_attachment` no
  longer fail with a bare, unhelpful "Tool call failed" when `destination_dir` can't actually be
  written to (a permissions error, or — as observed on macOS — the synthetic `/home` mount point,
  which rejects any direct `mkdir`/`open` under it with `[Errno 45] Operation not supported`). The
  underlying `os.makedirs`/`open` failure is now caught and re-raised as the connector's own
  `*ClientError` naming the path and asking for a different `destination_dir`, matching every other
  failure path these methods already had — previously the raw `OSError` skipped that wrapping
  entirely and fell through to the generic client-facing error message, leaving the calling agent
  with no way to tell what went wrong or that retrying with a different directory would help.

### Security

- **`privacyfence_get_sign_in_link` is deliberately not gated.** It issues a single-use,
  short-lived, localhost-only bootstrap credential for the approval UI, in local mode only, and it
  does so without asking for approval first — because the approval would have to be granted in the
  very UI the user cannot reach. An MCP client that can call this tool already holds
  equivalent-or-greater access through every other tool the daemon exposes, so this is not a new
  trust boundary. Every issue is recorded in the audit log under its own `sign_in_link_issued`
  decision.
- **Known limitation:** every tool advertised over `/mcp` carries the same read-only,
  non-destructive annotations regardless of its real effect. Those are MCP client UI hints, not a
  security boundary — the gate in the daemon is the real authorization. Whether that uniform
  advertisement should change is tracked in
  [issue #46](https://github.com/privacyfence/privacyfence/issues/46).
- The `starlette` floor was raised to 1.3.1, covering five CVEs found live in the previously
  permitted range. Two of them mattered directly here: an unvalidated `Host` header or request path
  could shift `request.url`'s authority, which both session-auth origin checks compare against as
  defense-in-depth behind the CSRF double-submit token.
- Attachment XML (DOCX/PPTX parts) is parsed with `defusedxml`, and zip-member decompression is
  capped — this content is attacker-controlled and is parsed *before* anyone approves anything.
- A security remediation programme closed a numbered list of findings across the new web surface,
  including: URL-scheme validation in the Markdown renderers; identity-rule spoofing through
  substring matching; spreadsheet formula injection in the audit export; session-based
  authentication replacing a persistent token; OIDC discovery-document validation with enforced
  HTTPS; absolute lifetime caps on refresh tokens and sessions; sanitized exception messages at
  client and log boundaries; a per-principal approval cap against denial of service; atomic writes
  and restrictive directory permissions; nonce-based CSP with `object-src`/`frame-src` and
  replace-not-extend header handling; HSTS, `Permissions-Policy`, and COOP headers;
  standards-aware `Host`-header allowlist parsing; and dynamic-client-registration resource
  controls on the org-mode OAuth provider.
- Dependency lock files and a scheduled dependency audit now gate the build, for the Python
  runtime and for the download Worker's own tree.
- `docs/security-and-compliance.md` now states the local-mode trust boundary explicitly: it is the
  operating-system user account, so a process running as the signed-in user — including an AI client
  with shell access, which is the normal local-mode install — can mint a session and release a
  pending approval without a browser. The CSRF, same-origin, TTL and expiry controls on that path are
  defenses against a hostile web page and against leaked credentials, not against local code
  execution, and the document previously left that easy to read more broadly than it holds. Nothing
  about the implementation changed; this corrects what is claimed for it, and names the work that
  closes the gap (issues #426, #427, #428). Org mode is unaffected — its daemon runs on a server the
  client has no loopback access to.

### Upgrading from 3.x

- **There is no menu bar icon.** Nothing opens when you launch the app, by design. To reach
  approvals and settings, ask your MCP client for a sign-in link (`privacyfence_get_sign_in_link`)
  and open it, or open the URL in `~/.privacyfence/settings_url`. Do not look in
  `privacyfence.log` — it redacts the code in that link on purpose.
- **Reinstall the Claude Desktop extension.** The 3.x bridge is gone; install the `PrivacyFence.mcpb`
  from this release. On macOS the shim also starts the daemon for you, so there is no separate
  "open the app first" step.
- **Your configuration and audit log stay where they are** (`~/.privacyfence/`). There is no config
  migration to run.
- **Claude Desktop has no Linux build.** On Debian/Ubuntu, connect an MCP client that speaks
  Streamable HTTP to the daemon's `/mcp` endpoint instead of using the `.mcpb`.
- **Organization mode is opt-in.** A local install behaves as before unless you install an
  organization configuration bundle.

## [3.4.7] — 2026-09-03

### Changed

- `drive_get_file_content` reads a Google Doc through the Docs API's structured document instead of
  a flattened plain-text export, and returns Markdown in the same dialect the Docs write tools
  accept — so a document you read round-trips back into `drive_write_doc_content` or
  `drive_docs_edit_content`. Headings, bold, italic, strikethrough, underline, inline code, links,
  highlights (including nested combinations), horizontal rules, nested lists, and real GFM tables
  with column alignment are all preserved. Non-default highlight and text colors come back as
  separate `highlights`/`text_colors` lists, since Markdown has no syntax for an arbitrary color.

  Note for anyone scripting against these tools: `find_text` still matches the document's plain,
  unformatted text, not the Markdown this now returns.

## [3.4.6] — 2026-09-02

### Added

- `drive_sheets_get_values` can read formulas and cell formatting, not just displayed values:
  `value_render_option` chooses between the formatted value, the raw value, and the formula text,
  and `include_formatting` returns a per-cell grid of bold/italic/colors/number format/alignment/
  wrap alongside the values.

## [3.4.5] — 2026-09-02

### Added

- `drive_sheets_format_range` gained cell text wrap (`wrap_strategy`) and vertical alignment
  (`vertical_alignment`), matching the Sheets UI's Overflow/Clip/Wrap and Top/Middle/Bottom options.

### Fixed

- Nested inline Markdown in the Google Docs write tools (a highlight wrapping bold, for example)
  silently dropped the inner formatting and leaked literal `**`/`==` into the document.
- `---`, `***`, and `___` thematic breaks were inserted as literal text; they now render as a real
  divider.

## [3.4.4] — 2026-08-28

### Fixed

- Slack performance overhaul: search and the approval popups it feeds were unusably slow.

## [3.4.3] — 2026-08-27

### Fixed

- The credit-card PII pattern no longer matches pair-grouped digit runs, which were producing false
  positives on ordinary numbers.

## [3.4.2] — 2026-08-27

### Added

- PII-refinement trials are captured in the audit log, so a redaction decision can be reviewed after
  the fact.

## [3.4.1] — 2026-08-26

### Added

- Google Apps Script connector.
- Auto-accept Rules page: the rule-type field is a dropdown, grant rows offer right-click copy-ID,
  and the ID hint is tool-specific.

### Fixed

- Re-reading a file PrivacyFence itself just wrote, unchanged, no longer asks for PII confirmation a
  second time.

## [3.4.0] — 2026-08-06

Rolls up `v3.4.0-beta1` through `v3.4.0-beta3`.

### Added

- Weekly-cached Slack user/channel and Telegram chat directories, warmed in the background, with
  manual refresh tools — names resolve without a round trip on every approval.
- Multi-button "Always allow" offering each matching auto-accept candidate rather than a single
  take-it-or-leave-it rule.
- GFM tables in `edit_doc_content`, and support for escaped brackets in Markdown link text.

### Changed

- Approval and settings windows appear only once their WebKit content has loaded, instead of
  flashing empty first, and their buttons moved into that content.
- The remaining `osascript` confirmation and picker dialogs were ported onto the AppKit+WKWebView
  bridge.
- PDF text extraction uses `pypdf` instead of Quartz/PDFKit.

### Fixed

- Slack API rate limits are handled inside paginated directory calls rather than surfacing as an
  error.

## [3.3.1] — 2026-08-04

### Added

- `slack_search_messages` takes a `days` parameter for time-bounded searches.

## [3.3.0] — 2026-08-04

Rolls up `v3.3.0-beta1` and `v3.3.0-beta2`.

### Added

- Slack participant-based lookup in `slack_search_messages`, and Slack message permalink parsing.

### Changed

- The daemon and policy layer were decoupled from the native macOS UI — the first step toward the
  web UI that lands in 4.0.
- The native menu-bar settings were replaced by a webview settings window. The tray item is now
  "Settings…".

### Fixed

- `settings.yaml` corruption caused by a PyObjC string subclass reaching the bridge payload.

## [3.2.0] — 2026-08-03

Rolls up `v3.2.0-beta`.

### Added

- Rich-text (Markdown) email bodies in Gmail drafts.
- `slack_create_group_chat`, for starting a new group DM.

### Changed

- Attachment previews render extracted Markdown instead of a QuickLook thumbnail.
- Drive/Sheets/Docs operation lists were consolidated into single sources of truth.

### Fixed

- The preview pane was missing on `confluence_download_attachment` and on Gmail drafts with
  attachments.

## [3.1.1] — 2026-07-31

### Fixed

- Confluence attachment download: wrong endpoint, missing OAuth scopes, and a missing UI label.

## [3.1.0] — 2026-07-31

### Added

- `confluence_list_attachments` and `confluence_download_attachment`.
- `gmail_*_with_attachments` draft tools.

### Fixed

- Confluence page bodies are converted to plain text before the approval popup and the PII scan, so
  the review shows readable text rather than storage-format markup.

## [3.0.0] — 2026-07-30

### Added

- **Attachment and file preview pipeline** — binary previews travel through the gate, images render
  in the approval window, non-image files fall back to a thumbnail, and PII detection runs on
  attachment, upload, and download content rather than text alone.
- **Privacy Filter window** — set per-category allow/redact/block policy from the menu bar instead
  of hand-editing configuration.
- **Daily update check** against GitHub Releases, with a menu bar alert when a newer version exists.
- Individually toggleable IP-address and financial-figure PII detection.
- `slack_list_dms` and `slack_list_group_chats`, with participant filtering.
- Category-based redaction for Contacts, Tasks, and Confluence, and a Calendar free/busy visibility
  toggle.

### Changed

- **Approval window redesign** — card-stack rendering for the review and popup dialogs, with dark
  mode following the system appearance.
- "Allow for 5 min" folded into Allow, disclosed in a caption rather than occupying its own button.
- The meeting-room directory syncs through a separate, narrowly scoped Google Cloud project instead
  of requiring Workspace admin scope on the Calendar connector.

### Fixed

- `drive_download_file` is gated before content leaves the daemon, not after.
- A crash (`EXC_BAD_ACCESS`) after many approval popups had been shown and dismissed — closed
  windows were hidden rather than released.
- The Privacy Filter window's "Change…" picker did nothing.
- Google Docs table insertion used the wrong start index to find the table it had just created.
- Calendar's "set working location" created a duplicate event instead of updating the existing one.
- The audit log recorded a confirmed-but-no-op rule or grant removal as if it had changed something.
- The update-check alert opens `http(s)` URLs only, falling back to the releases page otherwise.

## [2.0.3] — 2026-07-29

### Fixed

- Gmail draft `To`/`Cc` headers are kept on one unfolded line; folding them was breaking replies in
  Apple Mail.

## [2.0.2] — 2026-07-21

### Fixed

- Real names are resolved for hand-authored auto-accept rule values, not only for grants.

## [2.0.1] — 2026-07-21

### Fixed

- Daemon startup crash when an `auto_accept_rules` operation key was null.

## [2.0.0] — 2026-07-21

### Added

- Connector-scoped auto-accept grants.
- Preflight policy checks and an unattended-session mode for scheduled Cowork tasks.
- Read and propose-write access to auto-accept rules and grants from the bridge.
- Real per-connector brand icons in the approval dialog, and a redesigned approval pane (risk
  spine, quieter "Claude says" copy, link-style buttons).
- Richer Markdown formatting in the Google Docs write tools.

### Changed

- **The MCP bridge was rewritten in Node.js**, so the bundled `.mcpb` no longer ships a Python
  runtime for the bridge process.
- **macOS builds are code-signed and notarized**, removing the Gatekeeper workarounds earlier
  releases needed.
- Menu bar redesign: a rules-manager window, status colors, and label fixes.
- `unattended_sessions.enabled` moved from `settings.yaml` to `org_config.json`.

### Fixed

- The bridge self-heals against a slow or not-yet-ready daemon instead of dying.
- Stale reads from the IPC dedup cache after a same-arguments write.
- Index drift when writing consecutive nested list items to Google Docs, and a table placeholder
  stripped by the Docs API.
- PII and content-flag badges rendered stacked at row 0.
- Two segfaults: closing the Auto-accept Rules window, and a menu rebuild racing an open status-bar
  dropdown.
- Calendar-visibility auto-accept rules, and operations missing from the rules-manager window.

## [1.0.0] — 2026-07-10

First release with a stable connector and policy interface.

### Changed

- The README was split into a product overview plus a separate Technical Reference.

### Fixed

- Duplicate metadata removed from approval popup details.
- HTML emails render as plain text in the review, rather than as markup.

## [0.7.0] — 2026-07-10

### Added

- "Accept for 5 min" — a session-temporary auto-accept for repeated writes to the same file.
- Calendar out-of-office and working-location events; Jira issue transitions and custom fields.
- An `approved_sandbox_folder` rule covering `sheets.rename_sheet` and `sheets.format_range`.

### Changed

- Approval content across Gmail, Drive, Salesforce, Slack, Tasks, Calendar, Telegram, and Jira is
  human-readable rather than raw JSON.
- The PII detection gate applies to the read direction only.

### Fixed

- Sheets auto-accept rules never appeared in the menu.
- A malformed all-day event in `calendar_set_working_location`.

## [0.6.0] — 2026-07-09

### Added

- **PII detection gate** — likely personal data (Hungarian, English, German) triggers an extra
  confirmation, and overrides a matching auto-accept rule rather than being skipped by it.
- Gmail filter list/create/update and label list/create, including nested labels.
- An `approved_task_list` auto-accept rule for Google Tasks writes.

### Changed

- PII detection is scoped to message content, not envelope metadata; email addresses and phone
  numbers alone are no longer flagged.
- `trusted_sender_domain` matches subdomains.

### Fixed

- Identical retried IPC calls are deduplicated, so one request no longer produces two approval
  popups.
- `gated_call` always leaves an audit entry.
- Confluence OAuth tokens refresh on 403 and 404, not only 401.
- A `calendar_get_event_details`/`calendar_update_event` crash from a bad `supportsAttachments`
  argument.

## [0.5.0] — 2026-07-07

Rolls up `v0.5.0` through `v0.5.6` (2026-07-07 – 2026-07-08).

### Added

- A security, privacy, and compliance statement aimed at IT, GDPR, and AI Act reviewers.
- Contact creation and label add/remove in the Contacts connector, with personal and Workspace
  directory contacts kept separate.
- A development-vs-installed setup guide and `dev_start.sh`, for running a source build alongside a
  released one.
- Coding and testing guidelines, plus a test-coverage overhaul across every connector, the IPC
  transport, the menu bar, and the OAuth loopback.

### Fixed

- SSL errors and crashes caused by Google API service objects and TLS state being shared across
  threads (Contacts, Gmail attachment fetches, and others).
- Confluence space resolution crashed on a 404 instead of reporting "not found".
- A `NoneType` crash in auto-accept rule lookup.

## [0.4.0] — 2026-07-03

Rolls up `v0.4.0` through `v0.4.11` (2026-07-03 – 2026-07-06).

### Changed

- **The project was renamed from Loopline to PrivacyFence.**
- Approval popups were replaced by a branded native AppKit window.
- The bridge is distributed as a one-click Claude Desktop extension (`.mcpb`) instead of being
  registered by hand.
- The configuration framework was redesigned: the setup wizard is gone, replaced by an organization
  config bundle and browser-based OAuth.
- All tools are advertised to the MCP client as read-only (see
  [issue #46](https://github.com/privacyfence/privacyfence/issues/46) for the consequences of that
  choice, still open in 4.0).

### Added

- Google Sheets support in the Drive connector.
- `drive_upload_file` for binary uploads, accepting either a local path or `content_base64`.
- `gmail_reply_draft` / `gmail_reply_all_draft` with real thread continuation.
- Auto-accept rules extended to write operations, grouped by connector in the menu.

### Fixed

- Atlassian OAuth migrated to granular scopes (Confluence), with Jira reverted to classic scopes;
  Confluence Cloud calls were missing the `/wiki` path segment.
- The Salesforce OAuth redirect URI now satisfies its HTTPS-callback exception.
- SSL certificate verification failed on machines other than the build machine.
- An IPC line-length limit broke large file reads.
- Jira and Confluence required re-authentication on every app restart.
- Audit log directory mismatch, and a missing Excel export.

## [0.3.1] — 2026-06-29

Rolls up `v0.3.1` through `v0.3.11`, all released on 2026-06-29.

### Added

- `drive_download_file` — streams a large Drive file to disk and returns the path, instead of
  capping content inline.
- `drive_write_doc_content` — writes Markdown to a Google Doc with real rich formatting through the
  Docs API.
- Google Meet links and meeting-room booking on `calendar_create_event` / `calendar_update_event`,
  plus `calendar_list_rooms`.
- `gmail_archive_message`, and an optional `mark_unread` on `slack_send_message`.
- A `day_of_week` field on Calendar event results, so the weekday is never computed from the
  timestamp and got wrong.

### Fixed

- The accept workflow raced itself: approval tools now use a fresh blocking socket per call, so a
  confirm or deny can no longer end in "IPC connection closed" with no way to retry.
- `drive_download_file` on large files hit both an MCP timeout and an `httplib2` SSL bug; it streams
  through an authorized `requests` session now.
- Slack history, thread, and search tools called dict `.get()` on dataclass objects.
- `create_event` no longer forces `timeZone=UTC` over an ISO string that already carries an offset.
- Slack `mark_unread` resolves a user ID to its DM channel, and reports which scope is missing.

## [0.2.0] — 2026-06-25

Rolls up `v0.2.0` and `v0.2.1`.

### Added

- MCP tool annotations (`readOnlyHint`, `destructiveHint`) on every tool, so Claude Code and Cowork
  stop graying out "Allow for all tasks".

## [0.1.0] — 2026-06-25

Initial development releases (`v0.1.0` – `v0.1.3`), published under the project's original name,
**Loopline**.

### Added

- A local approval gate in front of Gmail, Drive, Calendar, Contacts, Tasks, Slack, Telegram, Jira,
  Confluence, and Salesforce, driven from a macOS menu bar app with a setup wizard, and exposed to
  an MCP client through a stdio bridge.
- A Slack setup guide, and two-step-verification (2FA) handling for Telegram in the setup wizard.

### Changed

- Slack uses a single user token (`xoxp-`), with the bot token dropped entirely, so the AI sees
  exactly what you see and no bot is visible to anyone else.

[Unreleased]: https://github.com/privacyfence/privacyfence/compare/v8.4.0...HEAD
[8.4.0]: https://github.com/privacyfence/privacyfence/compare/v8.3.3...v8.4.0
[8.3.2]: https://github.com/privacyfence/privacyfence/compare/v8.3.1...v8.3.2
[8.2.6]: https://github.com/privacyfence/privacyfence/compare/v8.2.5...v8.2.6
[8.2.5]: https://github.com/privacyfence/privacyfence/compare/v8.2.4...v8.2.5
[8.2.2]: https://github.com/privacyfence/privacyfence/compare/v8.2.1...v8.2.2
[8.1.0]: https://github.com/privacyfence/privacyfence/compare/v8.0.0...v8.1.0
[8.0.0]: https://github.com/privacyfence/privacyfence/compare/v7.0.2...v8.0.0
[7.0.2]: https://github.com/privacyfence/privacyfence/compare/v7.0.1...v7.0.2
[7.0.1]: https://github.com/privacyfence/privacyfence/compare/v7.0.0...v7.0.1
[7.0.0]: https://github.com/privacyfence/privacyfence/compare/v6.13.0...v7.0.0
[6.13.0]: https://github.com/privacyfence/privacyfence/compare/v6.12.0...v6.13.0
[6.12.0]: https://github.com/privacyfence/privacyfence/compare/v6.11.0...v6.12.0
[6.11.0]: https://github.com/privacyfence/privacyfence/compare/v6.10.0...v6.11.0
[6.10.0]: https://github.com/privacyfence/privacyfence/compare/v6.9.1...v6.10.0
[6.9.1]: https://github.com/privacyfence/privacyfence/compare/v6.8.2...v6.9.1
[6.8.2]: https://github.com/privacyfence/privacyfence/compare/v6.8.1...v6.8.2
[6.8.1]: https://github.com/privacyfence/privacyfence/compare/v6.8.0...v6.8.1
[6.8.0]: https://github.com/privacyfence/privacyfence/compare/v6.7.0...v6.8.0
[6.7.0]: https://github.com/privacyfence/privacyfence/compare/v6.6.2...v6.7.0
[6.6.2]: https://github.com/privacyfence/privacyfence/compare/v6.6.1...v6.6.2
[6.6.1]: https://github.com/privacyfence/privacyfence/compare/v6.6.0...v6.6.1
[6.6.0]: https://github.com/privacyfence/privacyfence/compare/v6.5.0...v6.6.0
[6.5.0]: https://github.com/privacyfence/privacyfence/compare/v6.4.0...v6.5.0
[6.4.0]: https://github.com/privacyfence/privacyfence/compare/v6.3.0...v6.4.0
[6.3.0]: https://github.com/privacyfence/privacyfence/compare/v6.2.0...v6.3.0
[6.2.0]: https://github.com/privacyfence/privacyfence/compare/v6.1.1...v6.2.0
[6.1.1]: https://github.com/privacyfence/privacyfence/compare/v6.1.0...v6.1.1
[6.1.0]: https://github.com/privacyfence/privacyfence/compare/v6.0.0...v6.1.0
[6.0.0]: https://github.com/privacyfence/privacyfence/compare/v5.9.1...v6.0.0
[5.9.1]: https://github.com/privacyfence/privacyfence/compare/v5.9.0...v5.9.1
[5.9.0]: https://github.com/privacyfence/privacyfence/compare/v5.8.1...v5.9.0
[5.8.1]: https://github.com/privacyfence/privacyfence/compare/v5.8.0...v5.8.1
[5.8.0]: https://github.com/privacyfence/privacyfence/compare/v5.7.0...v5.8.0
[5.7.0]: https://github.com/privacyfence/privacyfence/compare/v5.6.1...v5.7.0
[5.6.1]: https://github.com/privacyfence/privacyfence/compare/v5.6.0...v5.6.1
[5.6.0]: https://github.com/privacyfence/privacyfence/compare/v5.5.0...v5.6.0
[5.5.0]: https://github.com/privacyfence/privacyfence/compare/v5.4.0...v5.5.0
[5.4.0]: https://github.com/privacyfence/privacyfence/compare/v5.3.0...v5.4.0
[5.3.0]: https://github.com/privacyfence/privacyfence/compare/v5.2.1...v5.3.0
[5.2.1]: https://github.com/privacyfence/privacyfence/compare/v5.1.0...v5.2.1
[5.1.0]: https://github.com/privacyfence/privacyfence/compare/v5.0.0...v5.1.0
[5.0.0]: https://github.com/privacyfence/privacyfence/compare/v4.7.0...v5.0.0
[4.7.0]: https://github.com/privacyfence/privacyfence/compare/v4.6.1...v4.7.0
[4.6.1]: https://github.com/privacyfence/privacyfence/compare/v4.6.0...v4.6.1
[4.6.0]: https://github.com/privacyfence/privacyfence/compare/v4.5.0...v4.6.0
[4.5.0]: https://github.com/privacyfence/privacyfence/compare/v4.4.0...v4.5.0
[4.4.0]: https://github.com/privacyfence/privacyfence/compare/v4.3.0...v4.4.0
[4.3.0]: https://github.com/privacyfence/privacyfence/compare/v4.2.1...v4.3.0
[4.2.1]: https://github.com/privacyfence/privacyfence/compare/v4.1.5...v4.2.1
[4.1.5]: https://github.com/privacyfence/privacyfence/compare/v4.1.2...v4.1.5
[4.1.2]: https://github.com/privacyfence/privacyfence/compare/v4.0.0...v4.1.2
[4.0.0]: https://github.com/privacyfence/privacyfence/compare/v3.4.7...v4.0.0
[3.4.7]: https://github.com/privacyfence/privacyfence/compare/v3.4.6...v3.4.7
[3.4.6]: https://github.com/privacyfence/privacyfence/compare/v3.4.5...v3.4.6
[3.4.5]: https://github.com/privacyfence/privacyfence/compare/v3.4.4...v3.4.5
[3.4.4]: https://github.com/privacyfence/privacyfence/compare/v3.4.3...v3.4.4
[3.4.3]: https://github.com/privacyfence/privacyfence/compare/v3.4.2...v3.4.3
[3.4.2]: https://github.com/privacyfence/privacyfence/compare/v3.4.1...v3.4.2
[3.4.1]: https://github.com/privacyfence/privacyfence/compare/v3.4.0...v3.4.1
[3.4.0]: https://github.com/privacyfence/privacyfence/compare/v3.3.1...v3.4.0
[3.3.1]: https://github.com/privacyfence/privacyfence/compare/v3.3.0...v3.3.1
[3.3.0]: https://github.com/privacyfence/privacyfence/compare/v3.2.0...v3.3.0
[3.2.0]: https://github.com/privacyfence/privacyfence/compare/v3.1.1...v3.2.0
[3.1.1]: https://github.com/privacyfence/privacyfence/compare/v3.1.0...v3.1.1
[3.1.0]: https://github.com/privacyfence/privacyfence/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/privacyfence/privacyfence/compare/v2.0.3...v3.0.0
[2.0.3]: https://github.com/privacyfence/privacyfence/compare/v2.0.2...v2.0.3
[2.0.2]: https://github.com/privacyfence/privacyfence/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/privacyfence/privacyfence/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/privacyfence/privacyfence/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/privacyfence/privacyfence/compare/v0.7.0...v1.0.0
[0.7.0]: https://github.com/privacyfence/privacyfence/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/privacyfence/privacyfence/compare/v0.5.6...v0.6.0
[0.5.0]: https://github.com/privacyfence/privacyfence/compare/v0.4.11...v0.5.6
[0.4.0]: https://github.com/privacyfence/privacyfence/compare/v0.3.11...v0.4.11
[0.3.1]: https://github.com/privacyfence/privacyfence/compare/v0.2.1...v0.3.11
[0.2.0]: https://github.com/privacyfence/privacyfence/compare/v0.1.3...v0.2.1
[0.1.0]: https://github.com/privacyfence/privacyfence/releases/tag/v0.1.3
