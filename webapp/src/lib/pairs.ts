// The language pairs this site's installed app can sign in to. Each pair is its own deployment (bot, API,
// database); the site that serves "one app for all pairs" lists them in /pairs.json (written in the nginx
// config, see docs/miniapp/deployment.md § "One app for all pairs") and proxies /<id>/api to each API.
// Every other site has no such file and the app works with its own /api only, as before.
import type { FetchLike } from "./api";

export interface PairConfig {
  id: string; // "pl"
  api: string; // "/api" or "/de/api" — the base every API path is sent under
  label: string; // "PL", shown on the switcher; "" for the lone pair of a plain site
  bot: string | null; // the bot's username, for the sign-in hint ("send /login to @...")
}

export const SINGLE: PairConfig = { id: "main", api: "/api", label: "", bot: null };

const ID = /^[a-z0-9-]{1,20}$/;
const API = /^(\/[a-z0-9-]+)*\/api$/;
const BOT = /^[A-Za-z0-9_]{5,32}$/;

export function parsePairs(raw: unknown): PairConfig[] {
  const list = (raw as { pairs?: unknown } | null)?.pairs;
  if (!Array.isArray(list)) return [SINGLE];
  const pairs: PairConfig[] = [];
  for (const item of list as Record<string, unknown>[]) {
    const { id, api, label, bot } = item ?? {};
    if (typeof id !== "string" || !ID.test(id) || typeof api !== "string" || !API.test(api)) continue;
    if (pairs.some((pair) => pair.id === id || pair.api === api)) continue;
    pairs.push({
      id,
      api,
      label: typeof label === "string" ? label.slice(0, 20) : id.toUpperCase(),
      bot: typeof bot === "string" && BOT.test(bot) ? bot : null,
    });
  }
  return pairs.length > 0 ? pairs : [SINGLE];
}

export async function loadPairs(fetchImpl: FetchLike = (i, o) => fetch(i, o)): Promise<PairConfig[]> {
  try {
    const response = await fetchImpl("/pairs.json", { cache: "no-store" });
    // A plain site answers with index.html (the SPA fallback): not JSON, so a single pair.
    return response.ok ? parsePairs(await response.json()) : [SINGLE];
  } catch {
    return [SINGLE];
  }
}
