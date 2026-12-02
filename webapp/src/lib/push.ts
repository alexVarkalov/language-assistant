// Notifications for the installed app (Web Push): the service worker in public/sw.js shows them, this
// module subscribes the browser and tells the API. Never used inside Telegram.
// One browser subscription serves every language pair the app is signed in to (each pair's API is told
// about it); that needs the same VAPID key on all of them, so pairs with another key are left out.
import type { Api } from "./api";

export type PushState = "unsupported" | "denied" | "off" | "on";

const WORKER_URL = "/sw.js";

export function pushSupported(): boolean {
  return (
    typeof window !== "undefined" &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

// The VAPID public key from /api/me (base64url) as pushManager.subscribe() wants it.
export function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const base64 = base64url.replaceAll("-", "+").replaceAll("_", "/");
  const binary = atob(base64 + "=".repeat((4 - (base64.length % 4)) % 4));
  const bytes = new Uint8Array(new ArrayBuffer(binary.length));
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

// Whether a subscription was made with this server key (a new VAPID key on the server needs a new one).
export function sameKey(subscriptionKey: ArrayBuffer | null | undefined, serverKey: string): boolean {
  if (!subscriptionKey) return false;
  const a = new Uint8Array(subscriptionKey);
  const b = keyBytes(serverKey);
  return a.length === b.length && a.every((value, index) => value === b[index]);
}

export async function registerWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!pushSupported()) return null;
  try {
    // "none": the worker script is always fetched fresh, whatever nginx says about *.js caching.
    return await navigator.serviceWorker.register(WORKER_URL, { scope: "/", updateViaCache: "none" });
  } catch {
    return null;
  }
}

async function currentSubscription(): Promise<PushSubscription | null> {
  if (!pushSupported()) return null;
  const registration = await navigator.serviceWorker.getRegistration("/");
  return registration ? await registration.pushManager.getSubscription() : null;
}

export async function pushState(): Promise<PushState> {
  if (!pushSupported()) return "unsupported";
  if (Notification.permission === "denied") return "denied";
  return (await currentSubscription()) !== null ? "on" : "off";
}

async function send(apis: Api[], subscription: PushSubscription): Promise<void> {
  const json = subscription.toJSON();
  const body = { endpoint: subscription.endpoint, keys: { p256dh: json.keys?.p256dh ?? "", auth: json.keys?.auth ?? "" } };
  await Promise.all(apis.map((api) => api.subscribePush(body)));
}

// Asks for permission (must run from a tap) and subscribes. Resolves to the resulting state.
export async function enablePush(apis: Api[], serverKey: string): Promise<PushState> {
  if (!pushSupported()) return "unsupported";
  const permission = await Notification.requestPermission();
  if (permission !== "granted") return permission === "denied" ? "denied" : "off";
  await registerWorker();
  const registration = await navigator.serviceWorker.ready;
  let subscription = await registration.pushManager.getSubscription();
  if (subscription !== null && !sameKey(subscription.options.applicationServerKey, serverKey)) {
    await subscription.unsubscribe();
    subscription = null;
  }
  subscription ??= await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(serverKey),
  });
  await send(apis, subscription);
  return "on";
}

export async function disablePush(apis: Api[]): Promise<void> {
  const subscription = await currentSubscription();
  if (subscription === null) return;
  try {
    await Promise.all(apis.map((api) => api.unsubscribePush(subscription.endpoint)));
  } finally {
    // Even if the server is unreachable: a dead browser subscription makes the push service answer
    // 410 next time, and the server forgets it then.
    await subscription.unsubscribe();
  }
}

// Signing out of one pair while others stay: only that pair's server forgets this device.
export async function forgetPush(api: Api): Promise<void> {
  const subscription = await currentSubscription();
  if (subscription !== null) await api.unsubscribePush(subscription.endpoint);
}

// A pair's session died (401), so its server can't be told to stop: a new subscription for the pairs that
// remain leaves the old endpoint dead, and that server drops it on its next push (410).
export async function renewPush(apis: Api[], serverKey: string): Promise<void> {
  try {
    const subscription = await currentSubscription();
    if (subscription === null) return;
    await subscription.unsubscribe();
    if (apis.length > 0 && Notification.permission === "granted") await enablePush(apis, serverKey);
  } catch {
    // nothing better to do: worst case a reminder of the signed-out pair still arrives
  }
}

// On every start: re-send an existing subscription (the browser may have rotated it, or the server
// may have dropped it), re-subscribing when the server key changed. Silent: failures change nothing.
export async function syncPush(apis: Api[], serverKey: string): Promise<void> {
  try {
    const subscription = await currentSubscription();
    if (subscription === null || apis.length === 0) return;
    if (!sameKey(subscription.options.applicationServerKey, serverKey)) {
      // A stale subscription would show as "on" in Settings while nothing can reach it.
      if (Notification.permission === "granted") await enablePush(apis, serverKey);
      else await subscription.unsubscribe();
      return;
    }
    await send(apis, subscription);
  } catch {
    // offline or the API is down: the next start tries again
  }
}

// The home-screen badge counts every pair's due cards. The service worker updates one pair's count when its
// reminder arrives (keyed by the reminder's tag, "due-PL-RU"), so both sides keep the counts in one place.
const BADGE_CACHE = "vocab-badge";
const BADGE_URL = "/__badge-counts";

export function badgeTag(pair: { source: string; target: string }): string {
  return `due-${pair.source}-${pair.target}`;
}

export async function setBadgeCounts(counts: Record<string, number>): Promise<void> {
  setBadge(Object.values(counts).reduce((total, n) => total + n, 0));
  try {
    const cache = await caches.open(BADGE_CACHE);
    await cache.put(BADGE_URL, new Response(JSON.stringify(counts)));
  } catch {
    // no Cache API: the worker then knows only the pair of the latest reminder
  }
}

export function setBadge(count: number): void {
  const nav = navigator as Navigator & {
    setAppBadge?: (count?: number) => Promise<void>;
    clearAppBadge?: () => Promise<void>;
  };
  try {
    const result = count > 0 ? nav.setAppBadge?.(count) : nav.clearAppBadge?.();
    void result?.catch(() => {});
  } catch {
    // not supported
  }
}
