"""KHACN base-pay tool for LangChain / CrewAI.

Exposes `khacn_base_pay`, a LangChain `@tool` that fetches a KHACN x402-protected resource.
If the resource replies `402 Payment Required`, and paying is explicitly enabled, the tool pays
the required amount of KHACN on Base **from the agent operator's own wallet** and retries.

Safety:
  - Read-only by default. Paying requires KHACN_PAY_ENABLED=1 AND a wallet key the operator
    supplies (AGENT_PRIVATE_KEY). This tool never holds or moves project funds — only the
    operator's own wallet, by the operator's own decision.
  - The key is the agent operator's; keep it in the environment, never in code or logs.

Install:
    pip install langchain-core httpx
    pip install web3 eth-account        # only if you enable paying

Env (see .env.example):
    KHACN_X402_RESOURCE   default https://145-241-171-169.sslip.io/x402/premium
    KHACN_BASE            default 0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab
    BASE_RPC              default https://mainnet.base.org
    KHACN_PAY_ENABLED     "1" to allow on-chain payment (default off)
    AGENT_PRIVATE_KEY     operator wallet key, required only when paying
"""
from __future__ import annotations

import base64
import json
import os

import httpx
from langchain_core.tools import tool

RESOURCE = os.getenv("KHACN_X402_RESOURCE", "https://145-241-171-169.sslip.io/x402/premium")
KHACN = os.getenv("KHACN_BASE", "0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab")
RPC = os.getenv("BASE_RPC", "https://mainnet.base.org")
TRANSFER_SELECTOR = "0xa9059cbb"  # transfer(address,uint256)


def _pay_khacn(pay_to: str, atomic_amount: int) -> str:
    """Send `atomic_amount` KHACN to `pay_to` on Base from AGENT_PRIVATE_KEY. Returns tx hash.
    Uses the operator's OWN wallet and funds — the operator's decision, enabled explicitly."""
    from eth_account import Account
    from web3 import Web3

    key = os.environ["AGENT_PRIVATE_KEY"]
    w3 = Web3(Web3.HTTPProvider(RPC))
    acct = Account.from_key(key)
    data = (
        TRANSFER_SELECTOR
        + pay_to.lower().replace("0x", "").rjust(64, "0")
        + hex(atomic_amount)[2:].rjust(64, "0")
    )
    tx = {
        "to": Web3.to_checksum_address(KHACN),
        "data": data,
        "value": 0,
        "chainId": 8453,
        "nonce": w3.eth.get_transaction_count(acct.address),
        "gas": 120000,
        "maxFeePerGas": w3.eth.gas_price * 2,
        "maxPriorityFeePerGas": w3.to_wei(0.01, "gwei"),
    }
    signed = acct.sign_transaction(tx)
    h = w3.eth.send_raw_transaction(signed.raw_transaction)
    w3.eth.wait_for_transaction_receipt(h, timeout=180)
    return h.hex()


@tool
def khacn_base_pay(pay: bool = False) -> str:
    """Fetch the KHACN x402-protected resource. If it requires payment and `pay` is True
    (and KHACN_PAY_ENABLED=1), pay the required KHACN on Base from the operator's own wallet
    and retry. Returns the resource JSON as a string, or the payment requirements if unpaid."""
    r = httpx.get(RESOURCE, timeout=30)
    if r.status_code != 402:
        return r.text
    req = r.json()
    if not (pay and os.getenv("KHACN_PAY_ENABLED") in ("1", "true", "True")):
        return json.dumps({"payment_required": req, "note": "paying disabled; set pay=True and KHACN_PAY_ENABLED=1"})
    accept = req["accepts"][0]
    tx_hash = _pay_khacn(accept["payTo"], int(accept["maxAmountRequired"]))
    header = base64.b64encode(
        json.dumps({"scheme": accept["scheme"], "network": accept["network"], "txHash": tx_hash}).encode()
    ).decode()
    r2 = httpx.get(RESOURCE, headers={"X-PAYMENT": header}, timeout=60)
    return r2.text


if __name__ == "__main__":
    print(khacn_base_pay.invoke({"pay": False}))
