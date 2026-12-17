"""KHACN access gate — server-side "pay-or-hold KHACN" tier for the HOSTED endpoint.

What this does (and does not) enforce
-------------------------------------
This gate runs on the server WE host. It lets the basic tier stay free while a premium / high-volume
tier requires the caller to EITHER pay KHACN (x402) OR prove they HOLD at least a minimum KHACN
balance on Base. Verification is strictly READ-ONLY (on-chain balanceOf + signature recovery). The
server never holds keys and never moves funds.

Honest scope — read before relying on it:
  * It is enforceable ONLY on infrastructure we control (our hosted MCP/x402 endpoint). It CANNOT be
    enforced on a fork: anyone who runs their own copy of this open-source code controls their own
    server and can change or remove this gate. That is inherent to open source (MIT), not a bug. The
    real moat is the hosted service + official listing + brand, not an "unremovable" code lock.
  * The owner keeps full control via environment variables (below). Nothing here locks the owner out
    of their own server.

Configuration (all optional; gate is OFF by default so current free behaviour is unchanged):
    KHACN_GATE_MODE        off | hold | pay | pay_or_hold   (default: off)
    KHACN_MIN_HOLD         minimum KHACN (whole tokens) to satisfy "hold"   (default: 1000)
    KHACN_FREE_CALLS_DAY   free calls per client before the gate applies     (default: 50)
    KHACN_BASE             KHACN token on Base (default canonical address)
    BASE_RPC               read-only RPC (default https://mainnet.base.org)
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import httpx

KHACN = os.getenv("KHACN_BASE", "0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab")
RPC = os.getenv("BASE_RPC", os.getenv("X402_RPC", "https://mainnet.base.org"))
MODE = os.getenv("KHACN_GATE_MODE", "off").strip().lower()
MIN_HOLD = float(os.getenv("KHACN_MIN_HOLD", "1000"))
MIN_HOLD_ATOMIC = int(MIN_HOLD * 10 ** 18)
FREE_CALLS_DAY = int(os.getenv("KHACN_FREE_CALLS_DAY", "50"))
BALANCE_OF = "0x70a08231"  # balanceOf(address)
_COUNTER = Path(os.getenv("KHACN_GATE_COUNTER", "/tmp/khacn_gate_calls.json"))


def _rpc(method, params):
    r = httpx.post(RPC, timeout=20, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    return r.json().get("result")


def khacn_balance_atomic(address: str) -> int:
    """Read-only KHACN balance (atomic units) of `address` on Base."""
    data = BALANCE_OF + address.lower().replace("0x", "").rjust(64, "0")
    res = _rpc("eth_call", [{"to": KHACN, "data": data}, "latest"])
    return int(res, 16) if res and res != "0x" else 0


def holds_enough(address: str) -> bool:
    try:
        return khacn_balance_atomic(address) >= MIN_HOLD_ATOMIC
    except Exception:
        return False


def verify_holder_signature(address: str, message: str, signature: str) -> bool:
    """Confirm `address` signed `message` (proves wallet control). Needs eth_account."""
    try:
        from eth_account import Account
        from eth_account.messages import encode_defunct
        recovered = Account.recover_message(encode_defunct(text=message), signature=signature)
        return recovered.lower() == address.lower()
    except Exception:
        return False


def parse_siwe(message: str) -> dict:
    """Parse the fields we need from an EIP-4361 (SIWE) message. Line 2 is the address;
    'Nonce:' and 'Chain ID:' are key: value lines."""
    out = {"address": None, "nonce": None, "chain_id": None}
    lines = (message or "").splitlines()
    for ln in lines:
        s = ln.strip()
        if out["address"] is None and s.startswith("0x") and len(s) == 42:
            out["address"] = s
        elif s.lower().startswith("nonce:"):
            out["nonce"] = s.split(":", 1)[1].strip()
        elif s.lower().startswith("chain id:"):
            out["chain_id"] = s.split(":", 1)[1].strip()
    return out


def verify_siwe(message: str, signature: str) -> tuple[bool, object]:
    """Verify an EIP-4361 (SIWE) message: the signer (recovered via EIP-191 personal_sign)
    must equal the 'address' line. Returns (ok, {address, nonce, chain_id}) or (False, reason).
    Nonce anti-replay and freshness are enforced by the caller (the remote API)."""
    try:
        from eth_account import Account
        from eth_account.messages import encode_defunct
    except Exception:
        return False, "eth-account not installed"
    fields = parse_siwe(message)
    if not fields["address"]:
        return False, "no address line in SIWE message"
    if not fields["nonce"]:
        return False, "no Nonce in SIWE message"
    try:
        recovered = Account.recover_message(encode_defunct(text=message), signature=signature)
    except Exception as e:  # noqa: BLE001
        return False, f"bad signature: {type(e).__name__}"
    if recovered.lower() != fields["address"].lower():
        return False, "signature does not match SIWE address"
    return True, fields


def _free_allowance_ok(client_id: str) -> bool:
    """True while the client is still within the daily free allowance (and increments the count)."""
    if FREE_CALLS_DAY <= 0:
        return False
    today = time.strftime("%Y-%m-%d", time.gmtime())
    try:
        store = json.loads(_COUNTER.read_text())
    except Exception:
        store = {}
    if store.get("day") != today:
        store = {"day": today, "counts": {}}
    n = store["counts"].get(client_id, 0)
    store["counts"][client_id] = n + 1
    try:
        _COUNTER.write_text(json.dumps(store))
    except OSError:
        pass
    return n < FREE_CALLS_DAY


def access_decision(client_id: str, *, paid_ok: bool = False,
                    holder: str | None = None, message: str | None = None,
                    signature: str | None = None) -> tuple[bool, str]:
    """Decide access. Returns (allowed, reason).

    - mode off           : always allowed (free).
    - within free quota  : allowed (free tier).
    - mode pay           : allowed if a verified x402 payment (paid_ok) is present.
    - mode hold          : allowed if `holder` signed `message` AND holds >= MIN_HOLD KHACN.
    - mode pay_or_hold   : either of the above satisfies.
    """
    if MODE == "off":
        return True, "free (gate off)"
    if _free_allowance_ok(client_id):
        return True, "free allowance"
    hold_ok = bool(holder and message and signature
                   and verify_holder_signature(holder, message, signature) and holds_enough(holder))
    if MODE == "pay":
        return (paid_ok, "paid" if paid_ok else "payment required (x402)")
    if MODE == "hold":
        return (hold_ok, "holder verified" if hold_ok
                else f"hold >= {MIN_HOLD:g} KHACN required (signed proof)")
    if MODE == "pay_or_hold":
        if paid_ok:
            return True, "paid"
        if hold_ok:
            return True, "holder verified"
        return False, f"pay (x402) or hold >= {MIN_HOLD:g} KHACN required"
    return True, "free (unknown mode -> fail-open)"
