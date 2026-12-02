<script lang="ts">
  import { untrack } from "svelte";

  import { ApiError, type Api } from "../lib/api";
  import { t, type MessageKey } from "../lib/i18n";
  import { disablePush, enablePush, pushState, type PushState } from "../lib/push";
  import type { LangPair, Locale, SettingsUpdate, UserSettings } from "../lib/types";

  interface Props {
    api: Api;
    locale: Locale;
    langPair: LangPair;
    // The tab is showing: settings are fetched every time it is (the bot's /menu may have changed them).
    active: boolean;
    // Saved settings, so the parent can switch the app's language and time zone at once.
    onchange: (settings: UserSettings) => void;
    // Installed app only: the server's VAPID key when it sends notifications (null: no switch at all), and
    // every signed-in pair's API that shares it (one device subscription serves them all).
    pushKey?: string | null;
    pushApis?: Api[];
    // Installed app on the site with several pairs: each pair, signed in or not.
    languages?: { id: string; label: string; signedIn: boolean; current: boolean; signIn: () => void; open: () => void }[];
    onlogout?: () => void;
    logoutLabel?: string;
    onauthlost?: () => void;
  }

  let {
    api,
    locale,
    langPair,
    active,
    onchange,
    pushKey = null,
    pushApis = [api],
    languages = [],
    onlogout,
    logoutLabel,
    onauthlost,
  }: Props = $props();

  const LOCALE_NAMES: Record<string, string> = { en: "English", ru: "Русский" };

  let settings = $state<UserSettings | null>(null);
  let busy = $state(false);
  let status = $state("");
  let error = $state("");
  let push = $state<PushState | null>(null);
  let pushBusy = $state(false);
  let pushStatus = $state("");

  const deviceZone = (() => {
    try {
      return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
    } catch {
      return null;
    }
  })();

  // Every IANA zone the browser knows, for the picker; older browsers get the device zone only.
  const zones: string[] = (() => {
    const supported = (Intl as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf;
    const list = supported ? supported("timeZone") : [];
    return [...new Set(["UTC", ...(deviceZone ? [deviceZone] : []), ...list])].sort();
  })();

  $effect(() => {
    if (!active) return;
    untrack(() => {
      void load();
      if (pushKey !== null) void pushState().then((state) => (push = state));
    });
  });

  function fail(failure: unknown, prefix: MessageKey | null): void {
    if (failure instanceof ApiError && failure.status === 401 && onauthlost) {
      onauthlost();
      return;
    }
    const detail = failure instanceof Error ? failure.message : String(failure);
    error = prefix === null ? `${t(locale, "error_generic")} ${detail}` : t(locale, prefix, { error: detail });
  }

  async function load(): Promise<void> {
    if (busy) return;
    error = "";
    try {
      settings = await api.settings();
    } catch (failure) {
      fail(failure, null);
    }
  }

  async function save(update: SettingsUpdate): Promise<void> {
    if (busy) return;
    busy = true;
    status = "";
    error = "";
    try {
      settings = await api.updateSettings(update);
      onchange(settings);
      status = t(settings.locale, "settings_saved");
    } catch (failure) {
      fail(failure, "settings_failed");
    } finally {
      busy = false;
    }
  }

  async function togglePush(on: boolean): Promise<void> {
    if (pushKey === null || pushBusy) return;
    pushBusy = true;
    pushStatus = "";
    error = "";
    try {
      if (on) {
        push = await enablePush(pushApis, pushKey);
      } else {
        await disablePush(pushApis);
        push = "off";
      }
    } catch (failure) {
      fail(failure, "push_failed");
      push = await pushState();
    } finally {
      pushBusy = false;
    }
  }

  async function testPush(): Promise<void> {
    if (pushBusy) return;
    pushBusy = true;
    pushStatus = "";
    error = "";
    try {
      const { delivered } = await api.testPush();
      pushStatus = t(locale, delivered > 0 ? "push_test_sent" : "push_test_none");
    } catch (failure) {
      fail(failure, "push_failed");
    } finally {
      pushBusy = false;
    }
  }

  function reminderLabel(value: number, times: string[]): string {
    const key = `settings_reminders_${value}` as MessageKey;
    return t(locale, key, { times: times.join(", ") });
  }
</script>

<div class="settings">
  {#if settings === null}
    {#if error}
      <p class="error" role="alert">{error}</p>
      <button onclick={() => void load()}>{t(locale, "retry")}</button>
    {:else}
      <p class="hint">{t(locale, "loading")}</p>
    {/if}
  {:else}
    <section>
      <h3>{t(locale, "settings_language")}</h3>
      <div class="choices">
        {#each settings.locales as option (option)}
          <button
            class="choice"
            class:selected={option === settings.locale}
            aria-pressed={option === settings.locale}
            disabled={busy}
            onclick={() => option !== settings?.locale && void save({ locale: option })}
          >
            {LOCALE_NAMES[option] ?? option}
          </button>
        {/each}
      </div>
    </section>

    <section>
      <h3>{t(locale, "settings_reminders")}</h3>
      <div class="choices column">
        {#each settings.reminder_options as option (option.value)}
          <button
            class="choice"
            class:selected={option.value === settings.reminders_per_day}
            aria-pressed={option.value === settings.reminders_per_day}
            disabled={busy}
            onclick={() => option.value !== settings?.reminders_per_day && void save({ reminders_per_day: option.value })}
          >
            {reminderLabel(option.value, option.times)}
          </button>
        {/each}
      </div>
      {#if settings.reminders_per_day === 1}
        <label class="time">
          <span>{t(locale, "settings_reminder_time")}</span>
          <input
            type="time"
            step="60"
            disabled={busy}
            value={settings.daily_reminder_time}
            onchange={(event) => {
              const time = event.currentTarget.value;
              if (time !== "" && time !== settings?.daily_reminder_time) void save({ daily_reminder_time: time });
            }}
          />
        </label>
      {/if}
    </section>

    <section>
      <h3>{t(locale, "settings_timezone")}</h3>
      <select
        aria-label={t(locale, "settings_timezone")}
        disabled={busy}
        value={settings.timezone ?? ""}
        onchange={(event) => {
          const zone = event.currentTarget.value;
          if (zone !== "") void save({ timezone: zone });
        }}
      >
        {#if settings.timezone === null}
          <option value="">{t(locale, "settings_timezone_unset")}</option>
        {:else if !zones.includes(settings.timezone)}
          <option value={settings.timezone}>{settings.timezone}</option>
        {/if}
        {#each zones as zone (zone)}
          <option value={zone}>{zone}</option>
        {/each}
      </select>
      {#if deviceZone !== null && deviceZone !== settings.timezone}
        <button class="link" disabled={busy} onclick={() => void save({ timezone: deviceZone })}>
          {t(locale, "settings_timezone_device", { zone: deviceZone })}
        </button>
      {/if}
      <p class="hint">{t(locale, "settings_timezone_hint")}</p>
    </section>

    {#if pushKey !== null && push !== null}
      <section>
        <h3>{t(locale, "push_title")}</h3>
        {#if push === "on"}
          <p class="hint">✓ {t(locale, "push_on")}</p>
          <div class="choices">
            <button class="choice" disabled={pushBusy} onclick={() => void testPush()}>{t(locale, "push_test")}</button>
            <button class="choice" disabled={pushBusy} onclick={() => void togglePush(false)}>
              {t(locale, "push_disable")}
            </button>
          </div>
        {:else if push === "off"}
          <button disabled={pushBusy} onclick={() => void togglePush(true)}>{t(locale, "push_enable")}</button>
          <p class="hint">{t(locale, "push_off_hint")}</p>
        {:else if push === "denied"}
          <p class="hint">{t(locale, "push_denied")}</p>
        {:else}
          <p class="hint">{t(locale, "push_unsupported")}</p>
        {/if}
        {#if pushStatus}<p class="hint" aria-live="polite">{pushStatus}</p>{/if}
      </section>
    {/if}

    {#if languages.length > 1}
      <section>
        <h3>{t(locale, "languages_title")}</h3>
        {#each languages as language (language.id)}
          <div class="language">
            <span>{language.label}</span>
            {#if language.current}
              <span class="hint">✓</span>
            {:else if language.signedIn}
              <button class="link" onclick={language.open}>{t(locale, "languages_signed_in")} ›</button>
            {:else}
              <button class="link" onclick={language.signIn}>{t(locale, "languages_sign_in")}</button>
            {/if}
          </div>
        {/each}
        <p class="hint">{t(locale, "languages_hint")}</p>
      </section>
    {/if}

    <p class="status" aria-live="polite">
      {#if error}<span class="error">{error}</span>{:else}{status}{/if}
    </p>

    <p class="hint">{t(locale, "settings_pair", { source: langPair.source, target: langPair.target })}</p>
    {#if onlogout}
      <button class="link logout" onclick={onlogout}>{logoutLabel ?? t(locale, "logout")}</button>
    {/if}
  {/if}
</div>

<style>
  .settings {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 20px;
  }

  section {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .language {
    display: flex;
    justify-content: space-between;
    align-items: center;
    min-height: 40px;
    border-bottom: 1px solid var(--bg-secondary);
  }

  .language .link {
    padding: 8px 0;
  }

  h3 {
    margin: 0;
    font-size: 15px;
    font-weight: 600;
    color: var(--hint);
    text-transform: uppercase;
    letter-spacing: 0.02em;
  }

  p {
    margin: 0;
  }

  .choices {
    display: flex;
    gap: 8px;
  }

  .choices.column {
    flex-direction: column;
  }

  .choice {
    flex: 1;
    text-align: left;
    background: var(--bg-secondary);
    color: var(--text);
    border: 2px solid transparent;
  }

  .choice.selected {
    border-color: var(--button);
  }

  .choice.selected::before {
    content: "✓ ";
    color: var(--button);
  }

  .time {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }

  .time input {
    font: inherit;
    padding: 10px 12px;
    border: 1px solid var(--hint);
    border-radius: var(--radius);
    background: var(--bg-secondary);
    color: var(--text);
  }

  select {
    width: 100%;
    font: inherit;
    padding: 14px 16px;
    border: 1px solid var(--hint);
    border-radius: var(--radius);
    background: var(--bg-secondary);
    color: var(--text);
  }

  .link {
    align-self: flex-start;
    padding: 4px 0;
    text-align: left;
  }

  .status {
    min-height: 1.2em;
    font-size: 14px;
    color: var(--hint);
  }

  .error {
    color: var(--destructive);
    font-size: 14px;
  }

  .logout {
    align-self: center;
  }
</style>
