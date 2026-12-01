<script lang="ts">
  import { onMount } from "svelte";

  import { ApiError, bearerAuth, createApi, tmaAuth, type Api } from "./lib/api";
  import { t } from "./lib/i18n";
  import { browserLocale, clearToken, loadToken, saveToken } from "./lib/session";
  import { getWebApp } from "./lib/telegram";
  import type { Locale, Me, QueueResponse } from "./lib/types";
  import Blocked from "./screens/Blocked.svelte";
  import Done from "./screens/Done.svelte";
  import Login from "./screens/Login.svelte";
  import Review from "./screens/Review.svelte";

  type Screen = "loading" | "login" | "blocked" | "error" | "review" | "done";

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
    locale = browserLocale();
    const token = loadToken();
    if (token === null) {
      screen = "login";
      return;
    }
    api = createApi(bearerAuth(token));
    await loadQueue();
  }

  async function loadQueue(): Promise<void> {
    if (api === null) return;
    screen = "loading";
    try {
      me = await api.me();
      locale = me.locale;
      queue = await api.queue(50, firstCardId);
      screen = queue.cards.length === 0 ? "done" : "review";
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
    clearToken();
    api = null;
    me = null;
    queue = null;
    screen = "login";
  }

  async function logout(): Promise<void> {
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

  onMount(() => {
    void boot();
    // A home-screen app is resumed rather than reopened, so "all done" from yesterday would linger.
    const onVisible = (): void => {
      if (installed && document.visibilityState === "visible" && screen === "done") void loadQueue();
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
{:else if screen === "review" && api !== null && queue !== null && me !== null}
  <Review {api} {locale} cards={queue.cards} totalDue={queue.total_due} ondone={handleDone} />
{:else if me !== null}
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
