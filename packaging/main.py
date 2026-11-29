"""Entry point for PyInstaller (it needs a script instead of `python -m songbridge`).

`SongBridge --mcp` starts the MCP server for Claude instead of the web interface. The switch comes before
`songbridge.app` is imported: no Flask, no port, no browser, no self-update (docs/architecture.md 7.2).
"""

import sys

if __name__ == "__main__":
    if "--mcp" in sys.argv[1:]:
        from songbridge.mcp.server import run

        sys.exit(run())
    else:
        from songbridge.app import main

        main()
