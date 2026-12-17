/**
 * @khacn/plugin-base-pay — ElizaOS plugin.
 *
 * Action KHACN_BASE_PAY: fetch the KHACN x402-protected resource. If it returns 402 and paying is
 * enabled, pay the required KHACN on Base from the agent operator's OWN wallet (AGENT_PRIVATE_KEY),
 * then retry with the X-PAYMENT header.
 *
 * Safety: read-only by default (KHACN_PAY_ENABLED unset => discovery only). The plugin never holds
 * or moves project funds — only the operator's own wallet, by the operator's own decision.
 * Settlement asset: KHACN on Base 0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab (chainId 8453).
 */
import type { Action, IAgentRuntime, Memory, Plugin, State } from "@elizaos/core";

const RESOURCE = process.env.KHACN_X402_RESOURCE ?? "https://145-241-171-169.sslip.io/x402/premium";
const KHACN = (process.env.KHACN_BASE ?? "0xA4Fd4e032C43de2c0EfDDCe2ec4E27b6FAbBBBab") as `0x${string}`;
const RPC = process.env.BASE_RPC ?? "https://mainnet.base.org";

async function payKhacn(payTo: `0x${string}`, amount: bigint): Promise<string> {
  // Operator's own wallet and funds. Loaded lazily so discovery needs no signing deps.
  const { createWalletClient, http, encodeFunctionData } = await import("viem");
  const { privateKeyToAccount } = await import("viem/accounts");
  const { base } = await import("viem/chains");
  const account = privateKeyToAccount(process.env.AGENT_PRIVATE_KEY as `0x${string}`);
  const client = createWalletClient({ account, chain: base, transport: http(RPC) });
  const data = encodeFunctionData({
    abi: [{ name: "transfer", type: "function", stateMutability: "nonpayable",
            inputs: [{ name: "to", type: "address" }, { name: "amount", type: "uint256" }],
            outputs: [{ type: "bool" }] }],
    functionName: "transfer",
    args: [payTo, amount],
  });
  return client.sendTransaction({ to: KHACN, data, value: 0n });
}

export const khacnBasePayAction: Action = {
  name: "KHACN_BASE_PAY",
  similes: ["KHACN_X402", "PAY_KHACN", "KHACN_PREMIUM"],
  description: "Fetch the KHACN x402-protected resource; optionally pay in KHACN on Base to unlock it.",
  validate: async () => true,
  handler: async (_runtime: IAgentRuntime, _message: Memory, _state?: State, _opts?: unknown, callback?: Function) => {
    const r = await fetch(RESOURCE);
    if (r.status !== 402) {
      const text = await r.text();
      callback?.({ text });
      return true;
    }
    const req = await r.json();
    const pay = process.env.KHACN_PAY_ENABLED === "1" || process.env.KHACN_PAY_ENABLED === "true";
    if (!pay) {
      callback?.({ text: JSON.stringify({ payment_required: req, note: "set KHACN_PAY_ENABLED=1 to pay" }) });
      return true;
    }
    const accept = req.accepts[0];
    const txHash = await payKhacn(accept.payTo, BigInt(accept.maxAmountRequired));
    const header = Buffer.from(JSON.stringify({
      scheme: accept.scheme, network: accept.network, txHash,
    })).toString("base64");
    const r2 = await fetch(RESOURCE, { headers: { "X-PAYMENT": header } });
    callback?.({ text: await r2.text() });
    return true;
  },
  examples: [],
};

export const basePayPlugin: Plugin = {
  name: "khacn-base-pay",
  description: "Discover KHACN data and settle an x402 resource in KHACN on Base.",
  actions: [khacnBasePayAction],
};

export default basePayPlugin;
