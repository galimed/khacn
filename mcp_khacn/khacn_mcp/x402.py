#!/usr/bin/env python3
"""x402 KHACN — an "HTTP 402" payment rail for AI agents, settled in KHACN on Base
(READ-ONLY server).

Design (safe): NO keys, NO fund movement by this server. It gates a resource:
  - no payment -> HTTP 402 + payment requirements (payTo = project wallet, asset = KHACN, amount);
  - the agent itself pays KHACN on-chain to payTo, then replays the request with header
    X-PAYMENT (txHash);
  - the server VERIFIES the transfer on-chain (read-only RPC), anti-replay, then serves the resource.
Custom scheme "exact-khacn-tx" (KHACN does not implement EIP-3009): the proof is a confirmed
KHACN transfer to payTo.

Run:  python -m khacn_mcp.x402      (uvicorn, 127.0.0.1:$X402_PORT, default 8795; behind nginx /x402/)
Env:  X402_PAYEE, KHACN_BASE, X402_PRICE_KHACN, X402_RPC, X402_PORT, X402_HOST, X402_RESOURCE_URL
      Optional technical settlement notice (opt-in, off by default):
      X402_NOTIFY=1 + TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID -> one Telegram line per *verified*
      real settlement (BaseScan tx link). No marketing text, no price claims.
"""
import base64
import json
import os
import secrets
import time
from pathlib import Path

import httpx
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from . import gate  # server-side pay-or-hold access gate (OFF by default; owner-controlled via env)

HERE = Path(__file__).resolve().parent
USED = HERE / "x402_used.json"
PUBLIC_API = "https://startarcoins.com/api/public/khacn"
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"

PAYEE = os.getenv("X402_PAYEE", "0xD13674e9342D3DC3b904a56BCf5F28D8Ce1A3474")   # project treasury (receives KHACN)
KHACN = os.getenv("KHACN_BASE", "0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab")
PRICE_KHACN = float(os.getenv("X402_PRICE_KHACN", "10"))
PRICE_ATOMIC = int(PRICE_KHACN * 10 ** 18)
RPC = os.getenv("X402_RPC", "https://mainnet.base.org")
RESOURCE_URL = os.getenv("X402_RESOURCE_URL", "https://145-241-171-169.sslip.io/x402/premium")
NETWORK = "base"


def _rpc(method, params):
    r = httpx.post(RPC, timeout=20, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    return r.json().get("result")


def _used_load():
    try:
        return set(json.loads(USED.read_text()))
    except Exception:
        return set()


def _used_add(tx):
    s = _used_load()
    s.add(tx.lower())
    try:
        USED.write_text(json.dumps(sorted(s)))
    except OSError:
        pass


def _notify_settlement(info):
    """Opt-in technical Telegram notice on a verified real settlement. Never raises.
    Reuses the project convention (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID). Off unless X402_NOTIFY=1."""
    if os.getenv("X402_NOTIFY") not in ("1", "true", "True"):
        return
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return
    tx = info.get("txHash", "")
    msg = (
        "[KHACN x402] settlement verified on-chain\n"
        f"amount: {info.get('paid_khacn')} KHACN\n"
        f"from: {info.get('from')}\n"
        f"tx: https://basescan.org/tx/{tx}"
    )
    try:
        httpx.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            json={"chat_id": chat, "text": msg, "disable_web_page_preview": True},
            timeout=10,
        )
    except Exception:
        pass


def requirements():
    return {"x402Version": 1, "accepts": [{
        "scheme": "exact-khacn-tx", "network": NETWORK,
        "maxAmountRequired": str(PRICE_ATOMIC), "resource": RESOURCE_URL,
        "description": "KHACN premium data access, settled in KHACN on Base.",
        "mimeType": "application/json", "payTo": PAYEE, "maxTimeoutSeconds": 1200,
        "asset": KHACN, "extra": {
            "name": "KharYsma Coins", "symbol": "KHACN", "decimals": 18, "price_khacn": PRICE_KHACN,
            "how_to_pay": ("Send at least maxAmountRequired (atomic) of the asset (KHACN) on Base to payTo, then retry "
                           "this request with header X-PAYMENT = base64 of "
                           "{\"scheme\":\"exact-khacn-tx\",\"network\":\"base\",\"txHash\":\"0x..\",\"from\":\"0x..\"} "
                           "(or simply the 0x txHash). The server verifies the transfer on-chain, read-only.")}}]}


def parse_payment(header):
    h = (header or "").strip()
    if not h:
        return None
    if h.startswith("0x") and len(h) == 66:
        return {"txHash": h}
    for dec in (lambda x: base64.b64decode(x).decode(), lambda x: x):
        try:
            j = json.loads(dec(h))
            if isinstance(j, dict) and j.get("txHash"):
                return j
        except Exception:
            continue
    return None


def verify(payload):
    """(ok, info|reason): a KHACN transfer >= price to PAYEE, confirmed in this txHash and not already used."""
    tx = (payload.get("txHash") or "").lower()
    if not (tx.startswith("0x") and len(tx) == 66):
        return False, "invalid txHash"
    if tx in _used_load():
        return False, "payment already used (anti-replay)"
    rcpt = _rpc("eth_getTransactionReceipt", [tx])
    if not rcpt:
        return False, "transaction not found / not confirmed"
    if str(rcpt.get("status")).lower() not in ("0x1", "1"):
        return False, "transaction failed"
    payee = PAYEE.lower()[2:].rjust(64, "0")
    total, frm = 0, None
    for log in rcpt.get("logs", []):
        topics = log.get("topics", [])
        if (log.get("address", "").lower() == KHACN.lower() and topics
                and topics[0].lower() == TRANSFER_TOPIC and len(topics) >= 3
                and topics[2][-64:].lower() == payee):
            total += int(log.get("data", "0x0"), 16)
            frm = "0x" + topics[1][-40:]
    if total < PRICE_ATOMIC:
        return False, f"insufficient amount (received {total / 1e18:g} KHACN, required {PRICE_KHACN:g})"
    return True, {"from": frm, "paid_khacn": total / 1e18, "txHash": tx}


async def premium(request):
    # Payment path (always honoured): a verified KHACN settlement unlocks the resource.
    pay = parse_payment(request.headers.get("x-payment"))
    paid_ok, info = (verify(pay) if pay else (False, None))

    # Pay-or-hold gate (owner-controlled via env; OFF by default -> pay-only, unchanged behaviour).
    # When KHACN_GATE_MODE includes "hold", a signed proof of holding >= KHACN_MIN_HOLD also unlocks.
    if gate.MODE == "off":
        # Unchanged behaviour: the premium resource is pay-only.
        allowed, reason = (bool(paid_ok), "paid" if paid_ok else "payment required (x402)")
    else:
        client_id = (request.headers.get("x-forwarded-for")
                     or (request.client.host if request.client else "?")).split(",")[0].strip()
        allowed, reason = gate.access_decision(
            client_id,
            paid_ok=bool(paid_ok),
            holder=request.headers.get("x-holder"),
            message=request.headers.get("x-holder-msg"),
            signature=request.headers.get("x-holder-sig"),
        )
    if not allowed:
        body = requirements()
        body["gate"] = reason
        if pay and not paid_ok:
            body["error"] = info
        return JSONResponse(body, status_code=402)

    if paid_ok:
        _used_add(info["txHash"])
        _notify_settlement(info)
    else:
        info = {"access": reason}
    try:
        data = httpx.get(PUBLIC_API, timeout=20).json()
    except Exception:
        data = {}
    return JSONResponse(
        {"access": "granted", "paid_in": "KHACN",
         "receipt": {**info, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
         "premium": {k: data.get(k) for k in ("token", "base", "ethereum", "backed_1to1", "phase",
                                              "auction_link", "pool_id")}},
        headers={"X-PAYMENT-RESPONSE": base64.b64encode(json.dumps(info).encode()).decode()})


async def info(request):
    return JSONResponse({
        "service": "x402 KHACN payment rail", "network": NETWORK, "asset": KHACN, "symbol": "KHACN",
        "payTo": PAYEE, "price_khacn": PRICE_KHACN, "resource": RESOURCE_URL,
        "safe": "read-only server: no keys, no fund movement; it only verifies inbound KHACN payments on-chain",
        "mcp": "https://145-241-171-169.sslip.io/mcp/sse", "docs": "https://startarcoins.com",
        "contact": "contact@startarcoins.com"})


async def health(request):
    return JSONResponse({"ok": True})


# --- Remote hold-gated premium API (SIWE / EIP-4361) ------------------------------------
# Architecture (owner's design): ALL premium logic runs HERE, on the remote server we host. The
# open-source MCP client embeds NO premium code; it only forwards a SIWE signature. This server:
#   1) issues a one-time nonce (anti-replay);
#   2) verifies the SIWE (EIP-4361) signature -> recovers the wallet address;
#   3) reads KHACN balanceOf(address) on Base (read-only, no keys, no fund movement);
#   4) runs the premium tool and returns ONLY the RESULT, and ONLY if balance >= KHACN_MIN_HOLD
#      (default 1000 KHACN) -- or if an x402 payment is presented.
# Because the balance check is server-side, even someone holding both code halves cannot lift the
# lock without holding KHACN. The premium tool implementations live in a server-side module
# (khacn_premium_tools) that is NOT published in the open-source repo.
_NONCES = Path(os.getenv("KHACN_GATE_NONCES", "/tmp/khacn_gate_nonces.json"))
_SIWE_TTL = int(os.getenv("KHACN_SIWE_TTL", "3600"))


def _nonces_load():
    try:
        return json.loads(_NONCES.read_text())
    except Exception:
        return {}


def _nonces_save(d):
    try:
        _NONCES.write_text(json.dumps(d))
    except OSError:
        pass


def _issue_nonce() -> str:
    now = int(time.time())
    d = {k: v for k, v in _nonces_load().items() if now - v.get("ts", 0) < _SIWE_TTL}
    nonce = secrets.token_hex(16)
    d[nonce] = {"ts": now, "used": False}
    _nonces_save(d)
    return nonce


def _consume_nonce(nonce: str) -> bool:
    """One-time use: known, unused, fresh -> mark used and return True."""
    d = _nonces_load()
    rec = d.get(nonce or "")
    if not rec or rec.get("used") or (int(time.time()) - rec.get("ts", 0) >= _SIWE_TTL):
        return False
    rec["used"] = True
    d[nonce] = rec
    _nonces_save(d)
    return True


def _load_premium_tools():
    """Server-side premium implementations, not shipped in the open-source client. None if absent."""
    try:
        import khacn_premium_tools as t  # provided only on the hosted server
        return t
    except Exception:
        return None


async def premium_nonce(request):
    nonce = _issue_nonce()
    return JSONResponse({
        "nonce": nonce,
        "siwe_hint": ("Build an EIP-4361 message containing this Nonce, sign it with your "
                      "KHACN-holding wallet, then POST /x402/premium-call with "
                      "{siwe_message, signature, tool, args}."),
        "min_hold_khacn": gate.MIN_HOLD, "asset": KHACN, "network": NETWORK,
    })


async def premium_call(request):
    try:
        body = await request.json()
    except Exception:
        body = {}
    message = body.get("siwe_message", "")
    signature = body.get("signature", "")
    tool = body.get("tool", "")
    args = body.get("args", {}) or {}

    # Optional x402 payment path (alternative to holding).
    pay = parse_payment(request.headers.get("x-payment") or body.get("x_payment"))
    paid_ok, pay_info = (verify(pay) if pay else (False, None))

    siwe_ok, siwe = gate.verify_siwe(message, signature)
    nonce_ok = bool(siwe_ok and _consume_nonce(siwe.get("nonce")))
    address = siwe.get("address") if siwe_ok else None
    hold_ok = bool(nonce_ok and address and gate.holds_enough(address))

    if not (hold_ok or paid_ok):
        reason = ("payment accepted" if paid_ok else
                  (siwe if not siwe_ok else
                   "nonce invalid/replayed" if not nonce_ok else
                   f"insufficient KHACN (need >= {gate.MIN_HOLD:g})"))
        return JSONResponse({"error": "access denied", "reason": reason,
                             "min_hold_khacn": gate.MIN_HOLD, "asset": KHACN, "network": NETWORK},
                            status_code=402)
    if paid_ok:
        _used_add(pay_info["txHash"])
        _notify_settlement(pay_info)

    tools = _load_premium_tools()
    if tools is None:
        return JSONResponse({"error": "premium tools not installed on this host"}, status_code=503)
    fn = getattr(tools, tool, None)
    if not callable(fn):
        return JSONResponse({"error": f"unknown premium tool: {tool}",
                             "available": getattr(tools, "TOOLS", [])}, status_code=400)
    try:
        result = fn(**args) if isinstance(args, dict) else fn(args)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"error": f"tool error: {type(e).__name__}: {e}"}, status_code=500)
    return JSONResponse({"unlocked_by": "holding" if hold_ok else "payment",
                         "tool": tool, "result": result})


app = Starlette(routes=[
    Route("/x402/premium", premium),
    Route("/x402/info", info),
    Route("/x402/health", health),
    Route("/x402/premium-nonce", premium_nonce),
    Route("/x402/premium-call", premium_call, methods=["POST"]),
])


def main() -> None:
    import uvicorn
    uvicorn.run(app, host=os.getenv("X402_HOST", "127.0.0.1"), port=int(os.getenv("X402_PORT", "8795")))


if __name__ == "__main__":
    main()
