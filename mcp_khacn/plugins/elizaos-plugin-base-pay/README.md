# @khacn/plugin-base-pay — ElizaOS plugin

Adds the `KHACN_BASE_PAY` action to an ElizaOS agent: it fetches the KHACN x402-protected resource
and, if enabled, pays for it in KHACN on Base from the operator's own wallet.

## Install

```bash
npm install @khacn/plugin-base-pay
# or, from this repo:
npm install && npm run build
cp .env.example .env
```

## Register

```ts
import basePayPlugin from "@khacn/plugin-base-pay";

export const character = {
  name: "My Agent",
  plugins: [basePayPlugin],
};
```

Discovery (default) needs no wallet. To pay, set `KHACN_PAY_ENABLED=1` and provide
`AGENT_PRIVATE_KEY` (the operator's own Base wallet). The plugin sends the required KHACN to
`payTo` and retries with `X-PAYMENT`. It never moves project funds — only the operator's wallet,
on the operator's explicit decision.

---
Contact: contact@startarcoins.com
