"""Tests for stateless HTTP mode.

Verifies that the OAuth and header HTTP apps work correctly with
stateless_http=True, which prevents unbounded session accumulation
in StreamableHTTPSessionManager._server_instances.
"""

import sys

import pytest
from fastmcp import FastMCP
from key_value.aio.stores.memory import MemoryStore
from starlette.testclient import TestClient

from plane_mcp import __main__ as cli
from plane_mcp.auth import PlaneHeaderAuthProvider, PlaneOAuthProvider
from plane_mcp.server import get_allowed_client_redirect_uris

ALLOWED_REDIRECT_URI_PATTERNS = get_allowed_client_redirect_uris()


@pytest.fixture()
def oauth_mcp():
    """Build an OAuth MCP server with dummy credentials."""
    return FastMCP(
        "Plane MCP Server",
        auth=PlaneOAuthProvider(
            client_id="test-client-id",
            client_secret="test-client-secret",
            base_url="http://localhost:8211",
            plane_base_url="http://localhost:9999",
            plane_internal_base_url="http://localhost:9999",
            client_storage=MemoryStore(),
            required_scopes=["read", "write"],
            allowed_client_redirect_uris=ALLOWED_REDIRECT_URI_PATTERNS,
            require_authorization_consent=False,
        ),
    )


@pytest.fixture()
def header_mcp():
    """Build a header-auth MCP server."""
    return FastMCP(
        "Plane MCP Server (header-http)",
        auth=PlaneHeaderAuthProvider(
            required_scopes=["read", "write"],
        ),
    )


class TestStatelessHttpOAuth:
    """Verify OAuth HTTP app works in stateless mode."""

    def test_oauth_app_creates_with_stateless_flag(self, oauth_mcp):
        """http_app(stateless_http=True) should return a valid ASGI app."""
        app = oauth_mcp.http_app(stateless_http=True)
        assert app is not None

    def test_oauth_mcp_endpoint_responds(self, oauth_mcp):
        """The /mcp endpoint should accept POST requests in stateless mode."""
        app = oauth_mcp.http_app(stateless_http=True)
        client = TestClient(app, raise_server_exceptions=False)
        # POST to /mcp without auth should return 401, not a server error
        response = client.post("/mcp", json={"jsonrpc": "2.0", "method": "initialize", "id": 1})
        assert response.status_code in (401, 403)

    def test_oauth_register_endpoint_responds(self, oauth_mcp):
        """/register should still work in stateless mode."""
        app = oauth_mcp.http_app(stateless_http=True)
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/register",
            json={
                "redirect_uris": ["http://localhost:3000/callback"],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "client_secret_post",
            },
        )
        assert response.status_code == 201


class TestStatelessHttpHeader:
    """Verify header-auth HTTP app works in stateless mode."""

    def test_header_app_creates_with_stateless_flag(self, header_mcp):
        """http_app(stateless_http=True) should return a valid ASGI app."""
        app = header_mcp.http_app(stateless_http=True)
        assert app is not None

    def test_header_mcp_endpoint_responds(self, header_mcp):
        """The /mcp endpoint should accept POST requests in stateless mode."""
        app = header_mcp.http_app(stateless_http=True)
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post("/mcp", json={"jsonrpc": "2.0", "method": "initialize", "id": 1})
        # Without auth headers, expect 401/403, not 500
        assert response.status_code in (401, 403)


def test_api_key_only_mode_serves_authenticated_mcp_without_oauth(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["plane-mcp-server", "http-api-key"])
    monkeypatch.delenv("MCP_PATH_PREFIX", raising=False)
    monkeypatch.delenv("PLANE_OAUTH_PROVIDER_CLIENT_ID", raising=False)
    monkeypatch.delenv("PLANE_OAUTH_PROVIDER_CLIENT_SECRET", raising=False)

    async def validate_api_key(self, token):
        return token == "test-api-key"

    def check_app(app, **kwargs):
        path = "/http/api-key/mcp"
        headers = {"Accept": "application/json, text/event-stream"}
        initialize = {
            "jsonrpc": "2.0",
            "method": "initialize",
            "id": 1,
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        }
        with TestClient(app) as client:
            response = client.post(path, headers=headers, json=initialize)
            assert response.status_code == 401
            assert response.headers["www-authenticate"].startswith("Bearer")
            response = client.post(
                path,
                headers={**headers, "Authorization": "Bearer test-api-key", "X-Workspace-Slug": "test"},
                json=initialize,
            )
            assert response.status_code == 200
            assert "serverInfo" in response.text
            assert client.post("/http/mcp", headers=headers, json=initialize).status_code == 404
            assert client.get("/sse").status_code == 404

    monkeypatch.setattr(PlaneHeaderAuthProvider, "_validate_api_key", validate_api_key)
    monkeypatch.setattr(cli.uvicorn, "run", check_app)
    cli.main()
