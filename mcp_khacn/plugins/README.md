# KHACN agent plugins (`base-pay`)

Three small adapters that let third-party AI agents **discover** KHACN data and, optionally,
**settle** a protected resource in KHACN on Base via the x402 rail.

| Adapter | Runtime | Entry |
|---|---|---|
| `elizaos-plugin-base-pay/` | [ElizaOS](https://github.com/elizaOS/eliza) | `@khacn/plugin-base-pay` (action `KHACN_BASE_PAY`) |
| `langchain/` | LangChain / CrewAI | `base_pay_tool.py` (`@tool khacn_base_pay`) |
| `agentkit/` | [Coinbase AgentKit](https://github.com/coinbase/agentkit) | `BasePayActionProvider` |

## Design & safety

- The adapters perform the x402 flow: GET the resource → on `402` read the payment requirements
  → pay KHACN on Base → retry with the `X-PAYMENT` header → receive the resource.
- **Payment always uses the agent operator's OWN wallet and is the operator's own decision.**
  These adapters never ship project funds and never move the project's money. The payment step
  is opt-in (`KHACN_PAY_ENABLED` / an explicit argument) and off by default — without it the
  adapters only read public KHACN data.
- Settlement asset: KHACN on Base `0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab` (chainId `8453`).
- Resource / rail info: `https://145-241-171-169.sslip.io/x402/info`.

Each adapter has its own `README.md` and `.env.example`.

---
Contact / maintainer: **contact@startarcoins.com**
