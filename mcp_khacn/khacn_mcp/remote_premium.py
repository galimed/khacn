"""remote_premium — thin, open-source forwarder to the hosted KHACN premium API.

This module embeds NO premium logic. It only forwards a SIWE (EIP-4361) signature and a tool request
to the remote API, which runs the premium tool server-side and returns the result ONLY if the signing
wallet holds >= KHACN_MIN_HOLD KHACN on Base (or an x402 payment is presented). The lock lives on the
remote server, so having this code does not bypass it.

Opt-in: it is NOT registered by the default (free) server. To expose premium tools on your own MCP
server, call register(mcp) yourself.

Env:
    KHACN_PREMIUM_API   default https://145-241-171-169.sslip.io   (base URL of the hosted API)

Signing: supply a `siwe_message` + `signature` you produced with your own wallet (recommended), or
set AGENT_PRIVATE_KEY to let this helper build and sign a minimal SIWE message for you.
"""
from __future__ import annotations

import os
import time

import httpx

API_BASE = os.getenv("KHACN_PREMIUM_API", "https://145-241-171-169.sslip.io").rstrip("/")


def _nonce() -> dict:
    return httpx.get(f"{API_BASE}/x402/premium-nonce", timeout=20).json()


def _build_and_sign_siwe(nonce: str) -> tuple[str, str, str]:
    """Build a minimal EIP-4361 message for the operator's own wallet and sign it with
    AGENT_PRIVATE_KEY. Returns (address, message, signature). Operator's own key and decision."""
    from eth_account import Account
    from eth_account.messages import encode_defunct
    acct = Account.from_key(os.environ["AGENT_PRIVATE_KEY"])
    domain = os.getenv("KHACN_SIWE_DOMAIN", "startarcoins.com")
    issued = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    msg = (f"{domain} wants you to sign in with your Ethereum account:\n"
           f"{acct.address}\n\nAccess KHACN premium tools.\n\n"
           f"URI: https://{domain}\nVersion: 1\nChain ID: 8453\nNonce: {nonce}\nIssued At: {issued}")
    sig = acct.sign_message(encode_defunct(text=msg)).signature.hex()
    if not sig.startswith("0x"):
        sig = "0x" + sig
    return acct.address, msg, sig


def call_premium(tool: str, args: dict | None = None,
                 siwe_message: str | None = None, signature: str | None = None) -> dict:
    """Call a premium tool on the remote API. Provide a signed SIWE message + signature, or set
    AGENT_PRIVATE_KEY so this helper signs one for you. Returns the remote result (or an error)."""
    if not (siwe_message and signature):
        n = _nonce()["nonce"]
        _addr, siwe_message, signature = _build_and_sign_siwe(n)
    r = httpx.post(f"{API_BASE}/x402/premium-call", timeout=60,
                   json={"siwe_message": siwe_message, "signature": signature,
                         "tool": tool, "args": args or {}})
    try:
        return r.json()
    except Exception:
        return {"status": r.status_code, "text": r.text}


def register(mcp) -> None:
    """Register a single forwarding tool on an MCP server. No premium logic lives here."""
    @mcp.tool()
    def khacn_premium(tool: str, args: dict | None = None,
                      siwe_message: str | None = None, signature: str | None = None) -> dict:
        """Call a KHACN premium tool (khacn_quote_swap, khacn_holdings, khacn_pay_plan) on the hosted
        API. Requires a SIWE signature from a wallet holding KHACN; the remote server enforces the
        holding requirement and runs the tool. Pass a signed siwe_message+signature, or configure
        AGENT_PRIVATE_KEY to sign automatically."""
        return call_premium(tool, args, siwe_message, signature)
