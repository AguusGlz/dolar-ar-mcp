"""HTTP entry point. Vercel looks for an `app` variable in this file."""

from dolar_ar_mcp.server import create_app

app = create_app()
