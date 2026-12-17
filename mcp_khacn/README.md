# KHACN MCP server

A read-only [Model Context Protocol](https://modelcontextprotocol.io) server that exposes
KHACN (KharYsma Coins) on-chain data to AI agents, plus an **x402** (HTTP 402) settlement
rail that lets an agent pay for a protected resource in KHACN on **Base**.

- **Language:** Python (≥ 3.10)
- **Transport:** stdio (local) and SSE / streamable-HTTP (hosted)
- **Settlement asset:** KHACN on Base — `0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab` (chainId `8453`)
- **Safety:** strictly read-only. No private keys, no signing, no fund movement. The server
  only performs read-only HTTP/RPC calls and verifies inbound on-chain transfers.

## Tools

| Tool | Returns |
|---|---|
| `khacn_info` | Name, symbol, decimals, official contract addresses on Ethereum + Base, bridges, 1:1 backing proof |
| `khacn_supply` | Amount locked on Ethereum vs supply minted on Base, backing ratio, timestamp |
| `khacn_market` | Phase, auction start (UTC), Uniswap V4 `pool_id`, and live price / FDV / 24h volume once the pool exists |
| `khacn_links` | Official links: website, machine-readable API, Base + Ethereum explorers |

Source of truth: `https://startarcoins.com/api/public/khacn` (public, read-only). Pool price via
GeckoTerminal.

## Install & run

No build step; it is a standard Python MCP server.

```bash
# Run directly from the repository with uv (recommended, no install):
uvx --from "git+https://github.com/galimed/khacn#subdirectory=mcp_khacn" khacn-mcp

# Or install and run as a module:
pip install "git+https://github.com/galimed/khacn#subdirectory=mcp_khacn"
python -m khacn_mcp            # stdio transport (standard local MCP)
```

(It is a Python package — use `uvx` / `python -m`, not `npx`.)

## Connect an agent

**Claude Desktop / Claude Code / Cursor** — add to the MCP config
(`claude_desktop_config.json`, `mcp.json`, or your client's equivalent):

```json
{
  "mcpServers": {
    "khacn": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/galimed/khacn#subdirectory=mcp_khacn",
        "khacn-mcp"
      ]
    }
  }
}
```

Or, if installed locally:

```json
{
  "mcpServers": {
    "khacn": {
      "command": "python",
      "args": ["-m", "khacn_mcp"]
    }
  }
}
```

### Hosted (remote) endpoint

A hosted SSE endpoint is available for clients that connect to remote MCP servers:

```
https://145-241-171-169.sslip.io/mcp/sse
```

```json
{
  "mcpServers": {
    "khacn": { "url": "https://145-241-171-169.sslip.io/mcp/sse" }
  }
}
```

To run the hosted transport yourself:

```bash
python -m khacn_mcp sse        # env: MCP_HOST, MCP_PORT, MCP_SSE_PATH, MCP_MSG_PATH
```

## x402 settlement rail (optional)

`khacn_mcp/x402.py` is a small [x402](https://www.x402.org/)-style HTTP server that gates a
resource behind a KHACN payment on Base:

1. Unpaid request → `402 Payment Required` with payment requirements
   (scheme `exact-khacn-tx`, `network` `base`, `asset` = KHACN, `payTo` = project wallet, amount).
2. The agent pays KHACN on-chain to `payTo` **with its own funds and its own decision**, then
   replays the request with header `X-PAYMENT` (the `0x` txHash, or a base64 JSON payload).
3. The server verifies the transfer on-chain via a read-only RPC call (correct asset, recipient,
   amount; anti-replay), then serves the resource.

The server never holds keys and never moves funds — it only **verifies** inbound payments.

```bash
pip install "git+https://github.com/galimed/khacn#subdirectory=mcp_khacn[x402]"
python -m khacn_mcp.x402        # env: X402_PAYEE, KHACN_BASE, X402_PRICE_KHACN, X402_RPC, X402_PORT
```

Live info / health:

```
https://145-241-171-169.sslip.io/x402/info
https://145-241-171-169.sslip.io/x402/health
```

An optional, off-by-default technical settlement notice can post one line to Telegram per
**verified** settlement (`X402_NOTIFY=1` + `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`), with the
BaseScan transaction link. No marketing text, no price claims.

## Open core + hold-gated premium (remote, SIWE)

This repository is the **open-source core** (MIT): the read-only MCP server, the x402 rail, the agent
plugins, and a thin premium **forwarder** (`remote_premium.py`). They are free and drive adoption.

The **premium tools run on a remote API we host** — their implementation is **not** published here.
The open-source client embeds no premium logic; it only sends a **SIWE (EIP-4361)** signature. The
remote API then verifies the signature, reads the signer's KHACN balance on Base, and returns the
result **only if the balance is at least `KHACN_MIN_HOLD` (default 1000 KHACN)** — or if an x402
payment is presented:

```
GET  /x402/premium-nonce      -> { nonce, ... }
# build an EIP-4361 message containing that Nonce, sign it with your KHACN-holding wallet, then:
POST /x402/premium-call       { siwe_message, signature, tool, args }
                              -> { result }          (only if balanceOf >= KHACN_MIN_HOLD)
```

Verification is strictly read-only (EIP-191 signature recovery + on-chain `balanceOf`); the server
holds no keys and moves no funds. Because the balance check runs **server-side**, holding both halves
of the code does not lift the lock — only holding KHACN (or paying) does. One-time nonces prevent
replay. The gate is operator-controlled by env (`KHACN_GATE_MODE`, `KHACN_MIN_HOLD`) and off by
default. The durable advantage is the hosted service + official registry listing + brand, with KHACN
required to use the premium tier.

Register the forwarder on your own MCP server (opt-in; the default free server does not expose it):

```python
from khacn_mcp.server import mcp
from khacn_mcp.remote_premium import register
register(mcp)   # adds one tool that forwards SIWE-signed premium calls to the hosted API
```

## License

MIT — scoped to this `mcp_khacn/` directory only. See [LICENSE](LICENSE). Other parts of the
repository (notably `galimed/`) are under their own separate license.

---
Contact / maintainer: **contact@startarcoins.com**
