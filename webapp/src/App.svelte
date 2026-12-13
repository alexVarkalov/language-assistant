<script lang="ts">
  import { onMount } from "svelte";

  import { ApiError, bearerAuth, createApi, tmaAuth, type Api } from "./lib/api";
  import { t } from "./lib/i18n";
  import { loadPairs, SINGLE, type PairConfig } from "./lib/pairs";
  import { badgeTag, disablePush, forgetPush, registerWorker, renewPush, setBadgeCounts, syncPush } from "./lib/push";
  import { browserLocale, clearToken, loadPairChoice, loadToken, savePairChoice, saveToken } from "./lib/session";
  import { getWebApp } from "./lib/telegram";
  import type { Locale, Me, QueueResponse, UserSettings } from "./lib/types";
  import Add from "./screens/Add.svelte";
  import Blocked from "./screens/Blocked.svelte";
  import Done from "./screens/Done.svelte";
  import Login from "./screens/Login.svelte";
  import Review from "./screens/Review.svelte";
  import Settings from "./screens/Settings.svelte";
  import Tests from "./screens/Tests.svelte";
  import Words from "./screens/Words.svelte";

  type Screen = "loading" | "blocked" | "error" | "review" | "done";
  type Tab = "review" | "add" | "words" | "tests" | "settings";

  // A language pair the app is signed in to: inside Telegram just the bot's own; in the installed app any of
  // the pairs this site lists (lib/pairs.ts), each with its own token, API and account.
  interface Session {
    pair: PairConfig;
    api: Api;
    me: Me | null;
    due: number;
  }

  let screen = $state<Screen>("loading");
  let locale = $state<Locale>("en");
  let pairs = $state.raw<PairConfig[]>([SINGLE]);
  let sessions = $state.raw<Session[]>([]);
  let currentId = $state<string | null>(null);
  // Showing the sign-in screen for this pair.
  let signingIn = $state<PairConfig | null>(null);
  let queue = $state<QueueResponse | null>(null);
  let errorMessage = $state("");
  let gradedCount = $state(0);
  let lastNextReviewAt = $state<string | null>(null);
  // Opened inside Telegram (signed initData) or as the installed app (session tokens from /login).
  let installed = $state(false);
  // The tabs stay mounted (hidden, not destroyed), so a half-done review or a typed word survives a switch.
  let tab = $state<Tab>("review");

  const current = $derived(sessions.find((session) => session.pair.id === currentId) ?? null);
  const api = $derived(current?.api ?? null);
  const me = $derived(current?.me ?? null);
  // One device subscription serves every pair with the same VAPID key (all of them, when set up right).
  const pushKey = $derived(sessions.find((session) => session.me?.push_key)?.me?.push_key ?? null);
  const pushApis = $derived(
    pushKey === null ? [] : sessions.filter((session) => session.me?.push_key === pushKey).map((s) => s.api),
  );
  const others = $derived(sessions.filter((session) => session.pair.id !== currentId));

  const firstCardId = (() => {
    const raw = new URLSearchParams(window.location.search).get("card");
    const parsed = raw === null ? NaN : Number(raw);
    return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
  })();

  function update(id: string, patch: Partial<Session>): void {
    sessions = sessions.map((session) => (session.pair.id === id ? { ...session, ...patch } : session));
  }

  function bearerSession(pair: PairConfig, token: string): Session {
    return { pair, api: createApi(bearerAuth(token), undefined, pair.api), me: null, due: 0 };
  }

  async function boot(): Promise<void> {
    const tg = getWebApp();
    if (tg !== null && tg.initData !== "") {
      tg.ready();
      tg.expand();
      sessions = [{ pair: SINGLE, api: createApi(tmaAuth(tg.initData)), me: null, due: 0 }];
      currentId = SINGLE.id;
      await loadQueue();
      return;
    }
    installed = true;
    // Outside Telegram only: the worker shows the reminders (Web Push), see lib/push.ts.
    void registerWorker();
    locale = browserLocale();
    pairs = await loadPairs();
    sessions = pairs.flatMap((pair) => {
      const token = loadToken(pair.api);
      return token === null ? [] : [bearerSession(pair, token)];
    });
    if (sessions.length === 0) {
      signingIn = pairs[0] ?? SINGLE;
      return;
    }
    const saved = loadPairChoice();
    currentId = sessions.some((session) => session.pair.id === saved) ? saved : sessions[0]!.pair.id;
    await loadQueue();
    await refreshOthers();
    if (pushKey !== null) void syncPush(pushApis, pushKey);
  }

  // `quiet` keeps the current screen while loading (no full-screen spinner) and ignores failures: used to
  // pick up newly due cards on the "all done" screen without throwing away the Add tab.
  async function loadQueue(quiet = false): Promise<void> {
    const session = current;
    if (session === null) return;
    const id = session.pair.id;
    if (!quiet) screen = "loading";
    try {
      const fresh = await session.api.me();
      if (currentId !== id) return; // switched to another pair meanwhile
      update(id, { me: fresh });
      locale = fresh.locale;
      const loaded = await session.api.queue(50, firstCardId);
      if (currentId !== id) return;
      queue = loaded;
      update(id, { due: loaded.cards.length === 0 ? 0 : loaded.total_due });
      screen = loaded.cards.length === 0 ? "done" : "review";
      updateBadge();
    } catch (error) {
      if (currentId !== id) return;
      if (error instanceof ApiError && error.status === 403) {
        screen = "blocked";
        return;
      }
      if (installed && error instanceof ApiError && error.status === 401) {
        // The session expired or was revoked: ask for a new code.
        signedOut(id);
        return;
      }
      if (quiet) return;
      errorMessage = error instanceof Error ? error.message : String(error);
      screen = "error";
    }
  }

  // The other signed-in pairs: their due counts for the switcher, the "all done" screen and the badge.
  async function refreshOthers(): Promise<void> {
    await Promise.all(
      others.map(async (session) => {
        try {
          const fresh = await session.api.me();
          update(session.pair.id, { me: fresh, due: fresh.due_count });
        } catch (error) {
          if (error instanceof ApiError && error.status === 401) signedOut(session.pair.id);
        }
      }),
    );
    updateBadge();
  }

  // The home-screen badge a reminder set: the number still due, over every pair.
  function updateBadge(): void {
    if (!installed) return;
    const counts: Record<string, number> = {};
    for (const session of sessions) if (session.me !== null) counts[badgeTag(session.me.lang_pair)] = session.due;
    void setBadgeCounts(counts);
  }

  function openPair(id: string, force = false): void {
    if (id === currentId && !force) return;
    const next = sessions.find((session) => session.pair.id === id);
    if (next === undefined) return;
    currentId = id;
    savePairChoice(id);
    signingIn = null;
    queue = null;
    gradedCount = 0;
    lastNextReviewAt = null;
    if (next.me !== null) locale = next.me.locale;
    if (tab === "words" && next.me?.has_wordbank === false) tab = "review";
    if (tab === "tests" && next.me?.has_exercises !== true) tab = "review";
    window.scrollTo(0, 0);
    void loadQueue();
  }

  function handleLogin(token: string): void {
    const pair = signingIn;
    if (pair === null) return;
    saveToken(token, pair.api);
    const order = pairs.map((p) => p.id);
    sessions = [...sessions.filter((session) => session.pair.id !== pair.id), bearerSession(pair, token)].sort(
      (a, b) => order.indexOf(a.pair.id) - order.indexOf(b.pair.id),
    );
    openPair(pair.id, true);
    // A device that already gets notifications gets this pair's too.
    void loadQueue().then(() => {
      if (pushKey !== null) void syncPush(pushApis, pushKey);
    });
  }

  function signedOut(id: string, serverTold = false): void {
    const session = sessions.find((s) => s.pair.id === id);
    if (session === undefined) return;
    const key = pushKey;
    clearToken(session.pair.api);
    sessions = sessions.filter((s) => s.pair.id !== id);
    if (sessions.length === 0) {
      // Signed out of everything: this device must stop getting someone's reminders.
      void disablePush([]).catch(() => {});
      void setBadgeCounts({});
      currentId = null;
      queue = null;
      tab = "review";
      screen = "loading";
      signingIn = session.pair;
      return;
    }
    // A dead session can't tell its server to stop: a fresh subscription for the remaining pairs does.
    if (!serverTold && key !== null) void renewPush(pushApis, key);
    updateBadge();
    if (id === currentId) openPair(sessions[0]!.pair.id, true);
  }

  async function logout(): Promise<void> {
    const session = current;
    if (session === null) return;
    try {
      if (sessions.length === 1) await disablePush([session.api]);
      else await forgetPush(session.api);
    } catch {
      // the local cleanup in signedOut() still happens
    }
    try {
      await session.api.logout();
    } catch {
      // the token is dropped locally anyway; an orphaned session simply expires
    }
    signedOut(session.pair.id, true);
  }

  function handleDone(graded: number, nextReviewAt: string | null): void {
    gradedCount += graded;
    lastNextReviewAt = nextReviewAt;
    screen = "done";
    if (current !== null) update(current.pair.id, { due: 0 });
    updateBadge();
    void refreshOthers();
  }

  // Settings saved on the Settings tab: the app follows the new language and time zone at once.
  function settingsChanged(settings: UserSettings): void {
    locale = settings.locale;
    if (current?.me) update(current.pair.id, { me: { ...current.me, locale: settings.locale, timezone: settings.timezone ?? "UTC" } });
  }

  function selectTab(next: Tab): void {
    if (next === "review" && tab !== "review" && screen === "done") {
      void loadQueue(true);
      void refreshOthers();
    }
    tab = next;
  }

  const logoutLabel = $derived(
    sessions.length > 1 && current !== null ? t(locale, "logout_pair", { label: current.pair.label }) : undefined,
  );

  onMount(() => {
    void boot();
    // A home-screen app is resumed rather than reopened, so "all done" from yesterday would linger.
    const onVisible = (): void => {
      if (!installed || document.visibilityState !== "visible" || signingIn !== null) return;
      if (screen === "done") void loadQueue(true);
      void refreshOthers();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  });
</script>

{#if signingIn !== null}
  <Login
    {locale}
    pair={signingIn}
    pairs={installed ? pairs : []}
    onpick={(pair) => (signingIn = pair)}
    onlogin={handleLogin}
    oncancel={sessions.length > 0 ? () => (signingIn = null) : undefined}
  />
{:else}
  {#if installed && sessions.length > 1}
    <nav class="pairs" aria-label={t(locale, "languages_title")}>
      {#each sessions as session (session.pair.id)}
        <button
          class:active={session.pair.id === currentId}
          aria-current={session.pair.id === currentId ? "page" : undefined}
          onclick={() => openPair(session.pair.id)}
        >
          {session.pair.label}
          {#if session.due > 0}<span class="count">{session.due}</span>{/if}
        </button>
      {/each}
    </nav>
  {/if}

  {#if screen === "loading"}
    <div class="centered"><p class="hint">{t(locale, "loading")}</p></div>
  {:else if screen === "blocked"}
    <Blocked {locale} onlogout={installed ? () => void logout() : undefined} />
  {:else if screen === "error"}
    <div class="centered">
      <p>{t(locale, "error_generic")}</p>
      <p class="hint">{errorMessage}</p>
      <button onclick={() => void loadQueue()}>{t(locale, "retry")}</button>
    </div>
  {:else if me !== null && api !== null}
    {#key currentId}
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
            {logoutLabel}
            others={others
              .filter((session) => session.due > 0)
              .map((session) => ({
                label: session.pair.label,
                count: session.due,
                open: () => openPair(session.pair.id),
              }))}
          />
        {/if}
      </div>
      <div class="pane" class:hidden={tab !== "add"}>
        <Add {api} {locale} langPair={me.lang_pair} onauthlost={installed ? () => signedOut(currentId ?? "") : undefined} />
      </div>
      {#if me.has_wordbank}
        <div class="pane" class:hidden={tab !== "words"}>
          <Words
            {api}
            {locale}
            active={tab === "words"}
            onauthlost={installed ? () => signedOut(currentId ?? "") : undefined}
          />
        </div>
      {/if}
      {#if me.has_exercises}
        <div class="pane" class:hidden={tab !== "tests"}>
          <Tests
            {api}
            {locale}
            active={tab === "tests"}
            onauthlost={installed ? () => signedOut(currentId ?? "") : undefined}
          />
        </div>
      {/if}
      <div class="pane" class:hidden={tab !== "settings"}>
        <Settings
          {api}
          {locale}
          langPair={me.lang_pair}
          active={tab === "settings"}
          onchange={settingsChanged}
          pushKey={installed ? pushKey : null}
          {pushApis}
          languages={installed
            ? pairs.map((pair) => ({
                id: pair.id,
                label: pair.label,
                signedIn: sessions.some((session) => session.pair.id === pair.id),
                current: pair.id === currentId,
                signIn: () => (signingIn = pair),
                open: () => openPair(pair.id),
              }))
            : []}
          onlogout={installed ? () => void logout() : undefined}
          {logoutLabel}
          onauthlost={installed ? () => signedOut(currentId ?? "") : undefined}
        />
      </div>
    {/key}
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
      {#if me.has_exercises}
        <button class:active={tab === "tests"} aria-current={tab === "tests" ? "page" : undefined} onclick={() => selectTab("tests")}>
          <span aria-hidden="true">✍︎</span>
          {t(locale, "tab_tests")}
        </button>
      {/if}
      <button class:active={tab === "settings"} aria-current={tab === "settings" ? "page" : undefined} onclick={() => selectTab("settings")}>
        <span aria-hidden="true">⚙︎</span>
        {t(locale, "tab_settings")}
      </button>
    </nav>
  {/if}
{/if}

<style>
  /* The language switcher of the installed app signed in to several pairs. */
  .pairs {
    display: flex;
    gap: 8px;
    margin-bottom: 12px;
  }

  .pairs button {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 14px;
    background: var(--bg-secondary);
    color: var(--text);
    font-size: 15px;
  }

  .pairs button.active {
    background: var(--button);
    color: var(--button-text);
  }

  .pairs .count {
    font-size: 12px;
    opacity: 0.8;
  }

  .pane {
    flex: 1;
    display: flex;
    flex-direction: column;
  }

  .pane.hidden {
    display: none;
  }

  /* Sits at the bottom of #app's column, edge to edge, over the home-indicator inset; sticky, so a long
     pane (a wordbank topic) scrolls under it instead of pushing it below the fold. */
  .tabbar {
    position: sticky;
    bottom: 0;
    z-index: 1;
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
