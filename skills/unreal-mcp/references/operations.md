# Unreal MCP Operations and Recovery

Useful Unreal Editor console commands: `ModelContextProtocol.StartServer [port]`, `ModelContextProtocol.StopServer`, and `ModelContextProtocol.RefreshTools`.

If tools aren't available: ensure Unreal Editor is running on Windows, enable **Unreal MCP** (`ModelContextProtocol`) and **All Toolsets** (`AllToolsets`), check the Output Log, verify port `8000` (or custom project port) is bound on `127.0.0.1`, and restart the editor after enabling plugins. A server without `AllToolsets` can answer health checks while exposing no editor tools.

Discovery APIs differ slightly by engine build. Confirm the server's advertised MCP tools: `list_toolsets`, `describe_toolset` (UE 5.8) or `describe_toolsets` / `describe_tools` (UE 5.9), and `call_tool`. Inspect live schemas rather than guessing argument names.

The native Unreal MCP server is unauthenticated and intended solely for local development. Always keep `DefaultBindAddress=127.0.0.1`. Never bind `0.0.0.0`, `[::]`, or forward port `8000` over public tunnels or LAN proxies. Save assets or commit via Git before major edits, and verify changes afterward.

Official Epic documentation reference: https://dev.epicgames.com/documentation/unreal-engine/unreal-mcp-in-unreal-editor
