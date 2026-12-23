# Optional developer scripts

- `mcp_client.py` is a manual stdio smoke-test client for the root `mcp_server.py`.
  Run it from the repository root with `python scripts/mcp_client.py`.
- The old root `test.py` was an interactive manual runner that imported the full
  backend at module import time. It was removed; automated tests live in `tests/`.
