package WebUI {
    doc /* The embedded HTTP server: the MCP endpoint, the organisation sign-in and the web pages. */

    port def McpHttpPort {
        doc /* The streamable HTTP MCP endpoint that clients connect to. */
    }

    part def McpEndpoint {
        doc /* The HTTP MCP server. It authenticates clients, dispatches tool calls to connectors, serves the meta-tools and bridges file uploads and downloads. */
        port mcp : McpHttpPort;
    }

    part def WebServer {
        doc /* The web application that composes the routes and serves the approval, settings, admin, connect and security pages. */
    }

    part def IdentityAndOAuth {
        doc /* The organisation-mode authorization server. It signs users in against the organisation identity provider and manages sessions and consent. */
    }

    dependency from McpEndpoint to CoreGateway::ConnectorHost;
    dependency from McpEndpoint to CoreGateway::GateEngine;
    dependency from McpEndpoint to IdentityAndOAuth;
    dependency from McpEndpoint to Connectors::UpstreamMcpBridge;
    dependency from WebServer to McpEndpoint;
    dependency from WebServer to CoreGateway::GateEngine;
    dependency from WebServer to CoreGateway::ConnectorHost;
    dependency from WebServer to IdentityAndOAuth;
    dependency from WebServer to Connectors::ServiceClients;
    dependency from IdentityAndOAuth to SyncAndTools::DeploymentAndEdge;
}
