import { configWithoutCloudSupport } from '@n8n/node-cli/eslint';

export default [
	...configWithoutCloudSupport,
	// The node speaks MCP to PrivacyFence; see ADR 0346.
	{ rules: { '@n8n/community-nodes/no-mcp-protocol-client': 'off' } },
];
