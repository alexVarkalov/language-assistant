<script lang="ts">
  import { ApiError, login } from "../lib/api";
  import { t } from "../lib/i18n";
  import type { Locale } from "../lib/types";

  interface Props {
    locale: Locale;
    onlogin: (token: string) => void;
  }

  let { locale, onlogin }: Props = $props();

  let code = $state("");
  let busy = $state(false);
  let error = $state("");
  const digits = $derived(code.replace(/\D/g, ""));

  async function submit(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    if (busy || digits.length !== 6) return;
    busy = true;
    error = "";
    try {
      onlogin(await login(digits));
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) error = t(locale, "login_invalid");
      else if (failure instanceof ApiError && failure.status === 429) error = t(locale, "login_throttled");
      else error = `${t(locale, "error_generic")} ${failure instanceof Error ? failure.message : ""}`.trim();
    } finally {
      busy = false;
    }
  }
</script>

<form class="centered" onsubmit={submit}>
  <h1>{t(locale, "login_title")}</h1>
  <p class="hint">{t(locale, "login_body")}</p>
  <input
    bind:value={code}
    inputmode="numeric"
    autocomplete="one-time-code"
    maxlength="7"
    placeholder={t(locale, "login_code")}
    aria-label={t(locale, "login_code")}
  />
  <button type="submit" disabled={busy || digits.length !== 6}>{t(locale, "login_submit")}</button>
  {#if error}
    <p class="error" role="alert">{error}</p>
  {/if}
</form>

<style>
  h1 {
    margin: 0;
    font-size: 28px;
  }

  p {
    max-width: 320px;
  }

  input {
    width: 100%;
    max-width: 220px;
    font: inherit;
    font-size: 28px;
    letter-spacing: 0.2em;
    text-align: center;
    padding: 12px;
    border: 1px solid var(--hint);
    border-radius: var(--radius);
    background: var(--bg-secondary);
    color: var(--text);
  }

  input::placeholder {
    font-size: 16px;
    letter-spacing: normal;
  }

  button {
    width: 100%;
    max-width: 220px;
  }

  .error {
    color: var(--destructive);
  }
</style>
