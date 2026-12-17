"""KHACN base-pay action provider for Coinbase AgentKit (Python).

Registers `BasePayActionProvider` with two actions:
  - khacn_x402_info  : read the KHACN x402 rail info (read-only).
  - khacn_x402_pay   : fetch the x402-protected resource; if it returns 402, pay the required
                       KHACN on Base using the AgentKit **wallet provider** (the agent's own
                       wallet and funds, by the agent's own decision), then retry.

Safety: this provider never holds keys itself; it delegates signing/sending to AgentKit's
wallet provider. It never moves project funds. Settlement asset is KHACN on Base
(0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab, chainId 8453).

Install:
    pip install coinbase-agentkit httpx
"""
from __future__ import annotations

import base64
import json
import os

import httpx
from coinbase_agentkit import ActionProvider, EvmWalletProvider, create_action
from pydantic import BaseModel, Field

RESOURCE = os.getenv("KHACN_X402_RESOURCE", "https://145-241-171-169.sslip.io/x402/premium")
INFO = os.getenv("KHACN_X402_INFO", "https://145-241-171-169.sslip.io/x402/info")
KHACN = os.getenv("KHACN_BASE", "0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab")
TRANSFER_SELECTOR = "0xa9059cbb"  # transfer(address,uint256)


class InfoArgs(BaseModel):
    """No arguments."""


class PayArgs(BaseModel):
    confirm: bool = Field(default=False, description="Must be true to actually pay KHACN on-chain.")


class BasePayActionProvider(ActionProvider[EvmWalletProvider]):
    """Lets an AgentKit agent read KHACN data and settle an x402 resource in KHACN on Base."""

    def __init__(self) -> None:
        super().__init__("khacn-base-pay", [])

    def supports_network(self, network) -> bool:
        return str(getattr(network, "chain_id", "")) in ("8453", "base", "base-mainnet")

    @create_action(
        name="khacn_x402_info",
        description="Read the KHACN x402 payment-rail info (asset, payTo, price). Read-only.",
        schema=InfoArgs,
    )
    def khacn_x402_info(self, wallet_provider: EvmWalletProvider, args: dict) -> str:
        return httpx.get(INFO, timeout=20).text

    @create_action(
        name="khacn_x402_pay",
        description=(
            "Fetch the KHACN x402-protected resource. If it requires payment and confirm=true, "
            "pay the required KHACN on Base from this agent's own wallet, then retry and return "
            "the resource."
        ),
        schema=PayArgs,
    )
    def khacn_x402_pay(self, wallet_provider: EvmWalletProvider, args: dict) -> str:
        r = httpx.get(RESOURCE, timeout=30)
        if r.status_code != 402:
            return r.text
        req = r.json()
        if not args.get("confirm"):
            return json.dumps({"payment_required": req, "note": "call again with confirm=true to pay"})
        accept = req["accepts"][0]
        amount = int(accept["maxAmountRequired"])
        data = (
            TRANSFER_SELECTOR
            + accept["payTo"].lower().replace("0x", "").rjust(64, "0")
            + hex(amount)[2:].rjust(64, "0")
        )
        tx_hash = wallet_provider.send_transaction({"to": KHACN, "data": data, "value": 0})
        wallet_provider.wait_for_transaction_receipt(tx_hash)
        header = base64.b64encode(
            json.dumps({"scheme": accept["scheme"], "network": accept["network"],
                        "txHash": tx_hash if str(tx_hash).startswith("0x") else "0x" + str(tx_hash)}).encode()
        ).decode()
        return httpx.get(RESOURCE, headers={"X-PAYMENT": header}, timeout=60).text


def base_pay_action_provider() -> BasePayActionProvider:
    return BasePayActionProvider()
