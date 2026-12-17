# KHACN base-pay — Coinbase AgentKit action provider

`BasePayActionProvider` adds two AgentKit actions:

- `khacn_x402_info` — read the KHACN x402 rail info (read-only).
- `khacn_x402_pay` — fetch the x402-protected resource; on `402`, pay the required KHACN on Base
  using the agent's AgentKit wallet, then retry.

## Install

```bash
pip install coinbase-agentkit httpx
cp .env.example .env
```

## Use

```python
from coinbase_agentkit import AgentKit, AgentKitConfig
from base_pay_action_provider import base_pay_action_provider

agent_kit = AgentKit(AgentKitConfig(
    wallet_provider=my_evm_wallet_provider,   # your CDP/viem wallet on Base
    action_providers=[base_pay_action_provider()],
))
```

Payment uses the wallet AgentKit already manages for the agent (the agent's own funds, its own
decision via `confirm=true`). This provider holds no keys and never moves project funds. Settlement
asset: KHACN on Base `0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab` (chainId `8453`).

---
Contact: contact@startarcoins.com
