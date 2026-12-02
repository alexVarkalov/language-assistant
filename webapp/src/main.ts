import { mount } from "svelte";

import App from "./App.svelte";
import "./app.css";

// The visible height for #app (app.css). CSS viewport units are not it on iOS: in a home-screen app 100vh and
// 100dvh can include the status bar, and in Safari 100vh ignores the toolbar, so the column came out taller
// than the screen and the row above the tab bar ("Already know") was cut off. Telegram sets its own variable.
function trackAppHeight(): void {
  const set = () => document.documentElement.style.setProperty("--app-height", `${window.innerHeight}px`);
  set();
  window.addEventListener("resize", set);
  window.visualViewport?.addEventListener("resize", set);
}

trackAppHeight();
mount(App, { target: document.getElementById("app")! });
