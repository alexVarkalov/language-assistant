import { mount } from "svelte";

import App from "./App.svelte";
import "./app.css";
import { getWebApp } from "./lib/telegram";

// The visible height for #app outside Telegram (app.css). Neither CSS unit is it on iOS: in a home-screen app
// 100vh/100dvh can include the status bar, and in Safari 100vh ignores the toolbar, so the column came out
// taller than the screen and "Already know", the row above the tab bar, was cut off. Note telegram-web-app.js
// sets --tg-viewport-stable-height to 100vh when not inside Telegram, so that variable is only used there.
function trackAppHeight(): void {
  if ((getWebApp()?.initData ?? "") !== "") return; // Telegram: its own --tg-viewport-stable-height
  const set = () => document.documentElement.style.setProperty("--app-height", `${window.innerHeight}px`);
  set();
  window.addEventListener("resize", set);
  window.visualViewport?.addEventListener("resize", set);
}

trackAppHeight();
mount(App, { target: document.getElementById("app")! });
