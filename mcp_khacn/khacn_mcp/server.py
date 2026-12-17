"""KHACN MCP server (READ-ONLY) — lets any MCP client (Claude Desktop, Claude Code,
Cursor, or any agent runtime) query KHACN (KharYsma Coins) on Base natively.

Safety: NO keys, NO transactions, NO fund movement. Read-only HTTP calls to a public
source of truth (https://startarcoins.com/api/public/khacn) and GeckoTerminal for pool
price. Nothing here can sign or move anything.

Run:
    python -m khacn_mcp            # stdio transport (default, standard local MCP)
    khacn-mcp                      # same, via the console-script entry point
    python -m khacn_mcp sse        # hosted SSE/HTTP transport (for remote agents)
      env: MCP_HOST (def 127.0.0.1), MCP_PORT (def 8793), MCP_SSE_PATH (def /mcp/sse),
           MCP_MSG_PATH (def /mcp/messages/). Behind an nginx TLS proxy: https://<host>/mcp/sse
"""
from __future__ import annotations

import os
import sys

import httpx

# Compat mcp v1 (FastMCP) / v2 (renamed MCPServer). We target v1 (see pyproject: mcp<2).
try:
    from mcp.server.fastmcp import FastMCP as _MCP  # mcp v1
    from mcp.types import ToolAnnotations
except ModuleNotFoundError:  # pragma: no cover - mcp v2 renamed FastMCP to MCPServer
    from mcp.server.mcpserver import MCPServer as _MCP
    ToolAnnotations = None

API = "https://startarcoins.com/api/public/khacn"
GECKO = "https://api.geckoterminal.com/api/v2/networks/base/pools/{pool}"


def _build(transport: str) -> "_MCP":
    if transport == "stdio":
        return _MCP("khacn")
    kw = dict(
        host=os.getenv("MCP_HOST", "127.0.0.1"),
        port=int(os.getenv("MCP_PORT", "8793")),
        sse_path=os.getenv("MCP_SSE_PATH", "/mcp/sse"),
        message_path=os.getenv("MCP_MSG_PATH", "/mcp/messages/"),
        streamable_http_path=os.getenv("MCP_HTTP_PATH", "/mcp/http"),
    )
    # Behind nginx TLS the forwarded Host is the public domain: allow it (else 421 anti
    # DNS-rebinding). Server is strictly read-only, public data, no auth -> protection off.
    try:
        from mcp.server.transport_security import TransportSecuritySettings
        kw["transport_security"] = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    except Exception:  # version without this setting: nothing to do
        pass
    return _MCP("khacn", **kw)


_TRANSPORT = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("MCP_TRANSPORT", "stdio")).strip().lower()
if _TRANSPORT not in ("stdio", "sse", "streamable-http"):
    _TRANSPORT = "stdio"

mcp = _build(_TRANSPORT)

_RO = ToolAnnotations(readOnlyHint=True) if ToolAnnotations is not None else None


def _get(url: str) -> dict:
    r = httpx.get(url, timeout=20, headers={"accept": "application/json"})
    r.raise_for_status()
    return r.json()


@mcp.tool(annotations=_RO)
def khacn_info() -> dict:
    """KHACN (KharYsma Coins) identity + official contract addresses on Ethereum and Base,
    with the 1:1 backing proof (each KHACN on Base is covered by 1 KHACN locked on Ethereum)."""
    d = _get(API)
    return {
        "name": d["token"]["name"],
        "symbol": d["token"]["symbol"],
        "decimals": d["token"]["decimals"],
        "base": {"chain_id": 8453, "address": d["base"]["address"], "bridge": d["base"]["bridge"]},
        "ethereum": {"chain_id": 1, "address": d["ethereum"]["address"], "bridge": d["ethereum"]["bridge"]},
        "backed_1to1": d.get("backed_1to1"),
        "backing_ratio": d.get("backing_ratio"),
        "sources": d.get("sources"),
    }


@mcp.tool(annotations=_RO)
def khacn_supply() -> dict:
    """KHACN supply: amount locked on Ethereum vs supply minted on Base.
    Both must be equal (1:1 backing); any gap would signal a problem."""
    d = _get(API)
    return {
        "locked_in_bridge_ethereum": d["ethereum"]["locked_in_bridge"],
        "total_supply_base": d["base"]["total_supply"],
        "backing_ratio": d.get("backing_ratio"),
        "backed_1to1": d.get("backed_1to1"),
        "updated_at": d.get("updated_at"),
    }


@mcp.tool(annotations=_RO)
def khacn_market() -> dict:
    """KHACN market on Base: phase, auction start (UTC), V4 pool_id and auction link
    (auto-filled when the pool opens), and live price/FDV/volume if the pool exists."""
    d = _get(API)
    out = {
        "phase": d.get("phase"),
        "auction_start": d.get("auction_start"),
        "auction_link": d.get("auction_link") or None,
        "pool_id": d.get("pool_id") or None,
    }
    pool = d.get("pool_id")
    if pool:
        try:
            a = _get(GECKO.format(pool=pool))["data"]["attributes"]
            out["price_usd"] = a.get("base_token_price_usd")
            out["fdv_usd"] = a.get("fdv_usd")
            vol = a.get("volume_usd") or {}
            out["volume_24h_usd"] = vol.get("h24")
        except Exception as e:  # noqa: BLE001
            out["price_error"] = str(e)
    else:
        out["note"] = "Pool not created yet (pre-auction) — price unavailable."
    return out


@mcp.tool(annotations=_RO)
def khacn_links() -> dict:
    """Official KHACN links (website, machine-readable API, Base/Ethereum explorers, auction)."""
    d = _get(API)
    base = d["base"]["address"]
    eth = d["ethereum"]["address"]
    return {
        "website": "https://startarcoins.com",
        "api": API,
        "basescan": f"https://basescan.org/token/{base}",
        "etherscan": f"https://etherscan.io/token/{eth}",
        "auction": d.get("auction_link") or "https://startarcoins.com",
    }


def main() -> None:
    """Console-script entry point. Transport comes from argv[1] or $MCP_TRANSPORT (default stdio)."""
    mcp.run(transport=_TRANSPORT)


if __name__ == "__main__":
    main()
