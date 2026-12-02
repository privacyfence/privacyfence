package CoreGateway {
    doc /* The daemon process and the path every connector call takes before it reaches a provider. */

    port def GatedCallPort {
        doc /* The gated call that connectors use for every tool invocation. */
    }

    part def DaemonMain {
        doc /* The process entry point. It takes the single-instance lock, loads configuration, builds the connectors, starts the web server and handles shutdown. */
    }

    part def GateEngine {
        doc /* The central gate. It applies policy and auto-accept rules, asks for approval, runs the privacy filter and writes the audit entry for each connector call. */
        port gate : GatedCallPort;
    }

    part def ConnectorHost {
        doc /* The live registry of connectors, the abstract connector and tool types they implement, and the connector catalog. */
    }

    dependency from DaemonMain to GateEngine;
    dependency from DaemonMain to ConnectorHost;
    dependency from DaemonMain to Connectors::ServiceConnectors;
    dependency from DaemonMain to Connectors::ServiceClients;
    dependency from DaemonMain to WebUI::WebServer;
    dependency from DaemonMain to WebUI::IdentityAndOAuth;
    dependency from ConnectorHost to Connectors::ServiceConnectors;
    dependency from ConnectorHost to WebUI::McpEndpoint;
}
