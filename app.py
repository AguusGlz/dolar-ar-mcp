"""Punto de entrada HTTP. Vercel busca una variable `app` en este archivo."""

from dolar_ar_mcp.server import create_app

app = create_app()
