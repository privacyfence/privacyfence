# ADR 0346: The n8n node gives up n8n verification to keep its MCP client

## Status

Accepted — 2026-12-23. Implemented.
Relates to [ADR 0289](0289-the-n8n-node-ships-from-this-repository-and-is-published-with-provenance.md).
Relates to [ADR 0292](0292-the-n8n-node-carries-its-own-handshake-only-mcp-client.md).

## Context

Every `@n8n/node-cli` from 1.3.0 on errors on the node's MCP client with
`@n8n/community-nodes/no-mcp-protocol-client`: a package that speaks MCP is not eligible for n8n verification. With the
rule on, the node's build and lint tooling and `n8n-workflow` could not be updated.

## Decision

- The node keeps speaking MCP to PrivacyFence. It gives up n8n verification, and with it installation on n8n Cloud.
- `n8n/package.json` sets `n8n.strict` to `false`, because strict mode rejects any change to the lint configuration.
- `n8n/eslint.config.mjs` uses `configWithoutCloudSupport` and turns off `@n8n/community-nodes/no-mcp-protocol-client`.
  The configuration turns off no other community-node rule; the one line-level exception that was already there,
  `no-deprecated-workflow-functions` on the credential test's `request` call, stays.
- Dependabot ignores `typescript` 6.1.0 and later for `/n8n`: the `typescript-eslint` inside `@n8n/node-cli` does not
  support it and crashes on 7.
- [ADR 0292](0292-the-n8n-node-carries-its-own-handshake-only-mcp-client.md)'s client with no dependencies still stands,
  although verification no longer requires it: it keeps the audit surface small and `npm audit --omit=dev` blocking.
- [ADR 0296](0296-the-n8n-nodes-dev-tooling-advisories-wait-for-upstream-not-overrides.md)'s ban on `overrides` stays,
  because `@n8n/community-nodes/no-overrides-field` stays on.

## Alternatives considered

- **Staying on the old pins.** No updates to the lint and build tooling or to `n8n-workflow`.
- **Rewriting the node on a new REST API to stay verifiable.** A large change, and the documentation already requires a
  self-hosted n8n.

## Consequences

- The node cannot be installed on n8n Cloud and has no verified badge.
- The two Cloud-only rules, `no-restricted-globals` and `no-restricted-imports`, are no longer checked.
- TypeScript is held below 6.1.
- A later `@n8n/node-cli` may add rules that need the same decision.

## Verification

- `n8n/eslint.config.mjs`, `n8n/package.json`.
- The `n8n-node` job of `.github/workflows/tests.yml`.
- `.github/dependabot.yml`.

## Related

- Issue: [issue 1256](https://github.com/privacyfence/privacyfence/issues/1256).
- [ADR 0289](0289-the-n8n-node-ships-from-this-repository-and-is-published-with-provenance.md),
  [ADR 0292](0292-the-n8n-node-carries-its-own-handshake-only-mcp-client.md),
  [ADR 0296](0296-the-n8n-nodes-dev-tooling-advisories-wait-for-upstream-not-overrides.md).
