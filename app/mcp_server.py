from mcp.server.mcpserver import MCPServer

mcp = MCPServer(name="pcb-review")
app = mcp.streamable_http_app()
