try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:
    raise ImportError(
        "jnwb.mcp_server needs the optional 'mcp' package; install it with "
        "pip install 'jnwb[mcp]'."
    ) from exc

mcp = FastMCP("jnwb-mcp-server")
