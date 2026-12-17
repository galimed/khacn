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

## Open core + hold-gated premium

This repository is the **open-source core** (MIT): the read-only MCP server, the x402 rail, and the
agent plugins. They are free and drive adoption.

A separate **premium module** (`khacn_premium`, additional read-only tools such as `khacn_quote_swap`,
`khacn_holdings`, `khacn_pay_plan`) is **not** published here. It is delivered only to wallets that
prove they hold at least a minimum KHACN balance on Base, or that pay via x402:

```
GET  /gate/challenge          -> { nonce, sign_message: "KHACN-GATE:<nonce>" }
# sign that message with your KHACN-holding wallet, then:
GET  /gate/premium-code       headers: X-HOLDER, X-HOLDER-MSG, X-HOLDER-SIG
                              -> { package_b64 }   (base64 .tgz of khacn_premium)
```

Verification is strictly read-only (signature recovery + on-chain `balanceOf`); the server holds no
keys and moves no funds. The gate controls **who can acquire** the premium module (proof-of-holding
or payment); it cannot prevent redistribution by someone who already obtained it — inherent to any
delivered code. The durable advantage is the hosted service + official registry listing + brand,
with KHACN required to obtain and to use the premium tier. The gate is operator-controlled by env
(`KHACN_GATE_MODE`, `KHACN_MIN_HOLD`, `KHACN_FREE_CALLS_DAY`, `KHACN_PREMIUM_DIR`) and off by default.

## License

MIT — scoped to this `mcp_khacn/` directory only. See [LICENSE](LICENSE). Other parts of the
repository (notably `galimed/`) are under their own separate license.

---
Contact / maintainer: **contact@startarcoins.com**
