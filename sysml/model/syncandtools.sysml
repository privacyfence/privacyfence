package SyncAndTools {
    doc /* The units that ship around the daemon: the sync command line tool and the deployment and edge pieces. */

    part def SyncCli {
        doc /* The separately published sync package. It runs a recipe file as a plain MCP client, with no AI model, against the MCP endpoint. */
    }

    part def DeploymentAndEdge {
        doc /* The Docker image, the n8n community node, the OAuth relay worker and the Claude plugin that are shipped alongside the daemon. */
    }

    dependency from SyncCli to WebUI::McpEndpoint;
    dependency from DeploymentAndEdge to WebUI::McpEndpoint;
    dependency from DeploymentAndEdge to CoreGateway::DaemonMain;
    dependency from DeploymentAndEdge to SyncCli;
}
