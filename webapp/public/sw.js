// Service worker of the installed app: shows the reminders the bot sends by Web Push and opens the app
// when one is tapped. No offline cache: the app needs the API anyway. Registered only outside Telegram.
// Payload (vocab_bot/services/push.py): { title, body, tag, url, badge? }.

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { body: event.data ? event.data.text() : "" };
  }
  const shown = self.registration.showNotification(data.title || "Vocab", {
    body: data.body || "",
    tag: data.tag || "vocab",
    icon: "/icon-192.png",
    badge: "/icon-192.png",
    data: { url: data.url || "/" },
  });
  const badge =
    typeof data.badge === "number" && "setAppBadge" in self.navigator
      ? self.navigator.setAppBadge(data.badge).catch(() => {})
      : Promise.resolve();
  // iOS revokes the subscription of an app that receives a push without showing a notification.
  event.waitUntil(Promise.all([shown, badge]));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.url || "/", self.location.origin).href;
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const open = windows.find((client) => new URL(client.url).origin === self.location.origin);
      if (open) {
        await open.focus();
        return;
      }
      await self.clients.openWindow(target);
    })(),
  );
});
