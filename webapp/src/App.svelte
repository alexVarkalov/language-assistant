<script lang="ts">
  import { onMount } from "svelte";

  import { ApiError, bearerAuth, createApi, tmaAuth, type Api } from "./lib/api";
  import { t } from "./lib/i18n";
  import { disablePush, registerWorker, setBadge, syncPush } from "./lib/push";
  import { browserLocale, clearToken, loadToken, saveToken } from "./lib/session";
  import { getWebApp } from "./lib/telegram";
  import type { Locale, Me, QueueResponse, UserSettings } from "./lib/types";
  import Add from "./screens/Add.svelte";
  import Blocked from "./screens/Blocked.svelte";
  import Done from "./screens/Done.svelte";
  import Login from "./screens/Login.svelte";
  import Review from "./screens/Review.svelte";
  import Settings from "./screens/Settings.svelte";
  import Words from "./screens/Words.svelte";

  type Screen = "loading" | "login" | "blocked" | "error" | "review" | "done";
  type Tab = "review" | "add" | "words" | "settings";

  let screen = $state<Screen>("loading");
  let locale = $state<Locale>("en");
  let me = $state<Me | null>(null);
  let queue = $state<QueueResponse | null>(null);
  let api = $state<Api | null>(null);
  let errorMessage = $state("");
  let gradedCount = $state(0);
  let lastNextReviewAt = $state<string | null>(null);
  // Opened inside Telegram (signed initData) or as the installed app (a session token from /login).
  let installed = $state(false);
  // Both tabs stay mounted (hidden, not destroyed), so a half-done review or a typed word survives a switch.
  let tab = $state<Tab>("review");

  const firstCardId = (() => {
    const raw = new URLSearchParams(window.location.search).get("card");
    const parsed = raw === null ? NaN : Number(raw);
    return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
  })();

  async function boot(): Promise<void> {
    const tg = getWebApp();
    if (tg !== null && tg.initData !== "") {
      tg.ready();
      tg.expand();
      api = createApi(tmaAuth(tg.initData));
      await loadQueue();
      return;
    }
    installed = true;
    // Outside Telegram only: the worker shows the reminders (Web Push), see lib/push.ts.
    void registerWorker();
    locale = browserLocale();
    const token = loadToken();
    if (token === null) {
      screen = "login";
      return;
    }
    api = createApi(bearerAuth(token));
    await loadQueue();
  }

  // `quiet` keeps the current screen while loading (no full-screen spinner) and ignores failures: used to
  // pick up newly due cards on the "all done" screen without throwing away the Add tab.
  async function loadQueue(quiet = false): Promise<void> {
    if (api === null) return;
    if (!quiet) screen = "loading";
    try {
      const firstLoad = me === null;
      me = await api.me();
      locale = me.locale;
      if (installed && firstLoad && me.push_key) void syncPush(api, me.push_key);
      queue = await api.queue(50, firstCardId);
      screen = queue.cards.length === 0 ? "done" : "review";
      // The home-screen badge a reminder set: the number still due, or none.
      if (installed) setBadge(queue.cards.length === 0 ? 0 : queue.total_due);
    } catch (error) {
      if (error instanceof ApiError && error.status === 403) {
        screen = "blocked";
        return;
      }
      if (installed && error instanceof ApiError && error.status === 401) {
        // The session expired or was revoked: ask for a new code.
        signedOut();
        return;
      }
      if (quiet) return;
      errorMessage = error instanceof Error ? error.message : String(error);
      screen = "error";
    }
  }

  function handleLogin(token: string): void {
    saveToken(token);
    api = createApi(bearerAuth(token));
    void loadQueue();
  }

  function signedOut(): void {
    // The session is gone (or the user signed out): this device must stop getting someone's reminders.
    void disablePush(null).catch(() => {});
    setBadge(0);
    clearToken();
    api = null;
    me = null;
    queue = null;
    tab = "review";
    screen = "login";
  }

  async function logout(): Promise<void> {
    try {
      await disablePush(api);
    } catch {
      // the local unsubscribe in signedOut() still happens
    }
    try {
      await api?.logout();
    } catch {
      // the token is dropped locally anyway; an orphaned session simply expires
    }
    signedOut();
  }

  function handleDone(graded: number, nextReviewAt: string | null): void {
    gradedCount += graded;
    lastNextReviewAt = nextReviewAt;
    screen = "done";
  }

  // Settings saved on the Settings tab: the app follows the new language and time zone at once.
  function settingsChanged(settings: UserSettings): void {
    locale = settings.locale;
    if (me !== null) me = { ...me, locale: settings.locale, timezone: settings.timezone ?? "UTC" };
  }

  function selectTab(next: Tab): void {
    if (next === "review" && tab !== "review" && screen === "done") void loadQueue(true);
    tab = next;
  }

  onMount(() => {
    void boot();
    // A home-screen app is resumed rather than reopened, so "all done" from yesterday would linger.
    const onVisible = (): void => {
      if (installed && document.visibilityState === "visible" && screen === "done") void loadQueue(true);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  });
</script>

{#if screen === "loading"}
  <div class="centered"><p class="hint">{t(locale, "loading")}</p></div>
{:else if screen === "login"}
  <Login {locale} onlogin={handleLogin} />
{:else if screen === "blocked"}
  <Blocked {locale} onlogout={installed ? () => void logout() : undefined} />
{:else if screen === "error"}
  <div class="centered">
    <p>{t(locale, "error_generic")}</p>
    <p class="hint">{errorMessage}</p>
    <button onclick={() => void loadQueue()}>{t(locale, "retry")}</button>
  </div>
{:else if me !== null && api !== null}
  <div class="pane" class:hidden={tab !== "review"}>
    {#if screen === "review" && queue !== null}
      <Review {api} {locale} cards={queue.cards} totalDue={queue.total_due} ondone={handleDone} />
    {:else}
      <Done
        {locale}
        timezone={me.timezone}
        graded={gradedCount}
        nextReviewAt={lastNextReviewAt}
        canLoadMore={queue !== null && queue.total_due > queue.cards.length}
        onloadmore={() => void loadQueue()}
        onrefresh={installed ? () => void loadQueue() : undefined}
        onlogout={installed ? () => void logout() : undefined}
      />
    {/if}
  </div>
  <div class="pane" class:hidden={tab !== "add"}>
    <Add {api} {locale} langPair={me.lang_pair} onauthlost={installed ? signedOut : undefined} />
  </div>
  {#if me.has_wordbank}
    <div class="pane" class:hidden={tab !== "words"}>
      <Words {api} {locale} active={tab === "words"} onauthlost={installed ? signedOut : undefined} />
    </div>
  {/if}
  <div class="pane" class:hidden={tab !== "settings"}>
    <Settings
      {api}
      {locale}
      langPair={me.lang_pair}
      active={tab === "settings"}
      onchange={settingsChanged}
      pushKey={installed ? (me.push_key ?? null) : null}
      onlogout={installed ? () => void logout() : undefined}
      onauthlost={installed ? signedOut : undefined}
    />
  </div>
  <nav class="tabbar">
    <button class:active={tab === "review"} aria-current={tab === "review" ? "page" : undefined} onclick={() => selectTab("review")}>
      <span aria-hidden="true">🗂</span>
      {t(locale, "tab_review")}
    </button>
    <button class:active={tab === "add"} aria-current={tab === "add" ? "page" : undefined} onclick={() => selectTab("add")}>
      <span aria-hidden="true">＋</span>
      {t(locale, "tab_add")}
    </button>
    {#if me.has_wordbank}
      <button class:active={tab === "words"} aria-current={tab === "words" ? "page" : undefined} onclick={() => selectTab("words")}>
        <span aria-hidden="true">📚</span>
        {t(locale, "tab_words")}
      </button>
    {/if}
    <button class:active={tab === "settings"} aria-current={tab === "settings" ? "page" : undefined} onclick={() => selectTab("settings")}>
      <span aria-hidden="true">⚙︎</span>
      {t(locale, "tab_settings")}
    </button>
  </nav>
{/if}

<style>
  .pane {
    flex: 1;
    display: flex;
    flex-direction: column;
  }

  .pane.hidden {
    display: none;
  }

  /* Sits at the bottom of #app's column, edge to edge, over the home-indicator inset. */
  .tabbar {
    display: flex;
    margin: 12px -16px calc(-16px - env(safe-area-inset-bottom));
    padding-bottom: env(safe-area-inset-bottom);
    border-top: 1px solid var(--bg-secondary);
    background: var(--bg);
  }

  .tabbar button {
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
    padding: 8px 0 10px;
    border-radius: 0;
    background: none;
    color: var(--hint);
    font-size: 12px;
  }

  .tabbar button span {
    font-size: 20px;
    line-height: 1;
  }

  .tabbar button.active {
    color: var(--button);
  }
</style>
