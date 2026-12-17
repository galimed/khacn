# KHACN base-pay — LangChain / CrewAI tool

A single LangChain `@tool`, `khacn_base_pay`, that fetches the KHACN x402-protected resource and
(optionally) pays for it in KHACN on Base from the **operator's own wallet**.

## Install

```bash
pip install langchain-core httpx
pip install web3 eth-account   # only if you enable paying
cp .env.example .env           # then edit
```

## Use

```python
from base_pay_tool import khacn_base_pay

# Read-only discovery (default): returns payment requirements if the resource is gated.
print(khacn_base_pay.invoke({"pay": False}))

# Register with an agent:
from langchain.agents import initialize_agent
agent = initialize_agent([khacn_base_pay], llm, agent="zero-shot-react-description")
```

To actually pay, set `KHACN_PAY_ENABLED=1`, provide `AGENT_PRIVATE_KEY` (the operator's own
Base wallet), and call with `pay=True`. The tool sends the required KHACN to `payTo`, then retries
with the `X-PAYMENT` header. It never moves project funds — only the operator's wallet, on the
operator's explicit decision.

CrewAI: wrap the same callable as a `crewai_tools.BaseTool`, or call `khacn_base_pay.func` directly.

---
Contact: contact@startarcoins.com
