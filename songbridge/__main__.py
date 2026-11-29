"""python -m songbridge  ->  Weboberfläche starten;  python -m songbridge --mcp  ->  MCP-Server für Claude.

Die Weiche steht vor dem Import von songbridge.app: im MCP-Modus wird weder Flask geladen noch ein Port
belegt, kein Browser geöffnet und kein Update ausgeführt (docs/architecture.md 7.2).
"""

import sys

if "--mcp" in sys.argv[1:]:
    from songbridge.mcp.server import run

    sys.exit(run())
else:
    from songbridge.app import main

    main()
