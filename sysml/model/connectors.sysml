package Connectors {
    doc /* The connectors that expose business services as tools, and the clients behind them. */

    part def ServiceConnectors {
        doc /* The built-in connectors for mail, files, calendar, chat, tickets and similar services. Each defines its tool surface and sends every call through the gate. */
    }

    part def ServiceClients {
        doc /* The provider API clients and sign-in helpers that the connectors and the connect pages use, plus shared text and document helpers. */
    }

    part def UpstreamMcpBridge {
        doc /* A connector that proxies the tools of external upstream MCP servers, including their discovery, sign-in and saved tool lists. */
    }

    dependency from ServiceConnectors to CoreGateway::GateEngine;
    dependency from ServiceConnectors to CoreGateway::ConnectorHost;
    dependency from ServiceConnectors to ServiceClients;
    dependency from UpstreamMcpBridge to CoreGateway::GateEngine;
    dependency from UpstreamMcpBridge to CoreGateway::ConnectorHost;
}
