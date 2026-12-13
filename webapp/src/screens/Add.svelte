<script lang="ts">
  import { ApiError, type Api } from "../lib/api";
  import { formatInterval, t } from "../lib/i18n";
  import { hapticSuccess } from "../lib/telegram";
  import type { CsvImportResult, LangPair, Locale, SavedCard, Translation } from "../lib/types";

  interface Props {
    api: Api;
    locale: Locale;
    langPair: LangPair;
    // The session is gone (installed app only): the parent shows the login screen.
    onauthlost?: () => void;
  }

  let { api, locale, langPair, onauthlost }: Props = $props();

  let text = $state("");
  let busy = $state(false);
  let error = $state("");
  let translation = $state<Translation | null>(null);
  let saved = $state<SavedCard[]>([]);
  let input = $state<HTMLInputElement | null>(null);
  let filePicker = $state<HTMLInputElement | null>(null);
  let imported = $state<CsvImportResult | null>(null);
  // Import state lives next to the import button (bottom of the tab), apart from the translate flow above.
  let importing = $state(false);
  let importError = $state("");

  function fail(failure: unknown, message: (code: string, detail: string) => string): void {
    if (failure instanceof ApiError && failure.status === 401 && onauthlost) {
      onauthlost();
      return;
    }
    const detail = failure instanceof Error ? failure.message : String(failure);
    error = message(failure instanceof ApiError ? failure.code : "", detail);
  }

  async function submit(event: SubmitEvent): Promise<void> {
    event.preventDefault();
    const word = text.trim();
    if (busy || word === "") return;
    busy = true;
    error = "";
    translation = null;
    try {
      translation = await api.translate(word);
    } catch (failure) {
      fail(failure, (_code, detail) => t(locale, "add_failed", { error: detail }));
    } finally {
      busy = false;
    }
  }

  async function save(index: number): Promise<void> {
    if (busy || translation === null) return;
    busy = true;
    error = "";
    try {
      const card = await api.saveTranslation(translation.id, index);
      hapticSuccess();
      saved = [card, ...saved].slice(0, 5);
      translation = null;
      text = "";
      input?.focus();
    } catch (failure) {
      fail(failure, (code, detail) =>
        code === "translation_not_found" ? t(locale, "add_expired") : `${t(locale, "error_generic")} ${detail}`,
      );
      if (failure instanceof ApiError && failure.code === "translation_not_found") translation = null;
    } finally {
      busy = false;
    }
  }

  async function importFile(event: Event): Promise<void> {
    const picker = event.currentTarget as HTMLInputElement;
    const file = picker.files?.[0];
    picker.value = ""; // picking the same file again should import again
    if (busy || importing || file === undefined) return;
    importing = true;
    importError = "";
    imported = null;
    try {
      imported = await api.importCsv(file);
      hapticSuccess();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401 && onauthlost) {
        onauthlost();
        return;
      }
      const code = failure instanceof ApiError ? failure.code : "";
      const detail = failure instanceof Error ? failure.message : String(failure);
      if (code === "csv_too_large" || code === "csv_too_many") importError = t(locale, "add_import_too_large");
      else if (code === "csv_encoding") importError = t(locale, "add_import_encoding");
      else if (code === "csv_no_words" || code === "csv_unreadable") importError = t(locale, "add_import_no_words");
      else importError = t(locale, "add_import_failed", { error: detail });
    } finally {
      importing = false;
    }
  }

  function importSummary(result: CsvImportResult): string {
    const skipped = result.skipped > 0 ? t(locale, "add_import_skipped", { skipped: result.skipped }) : "";
    if (result.added === 0 && result.existing > 0) {
      return t(locale, "add_import_nothing_new", { existing: result.existing }) + skipped;
    }
    return t(locale, "add_import_done", { added: result.added, existing: result.existing }) + skipped;
  }

  function firstReviewIn(card: { first_review_at: string }): string {
    return formatInterval(Math.max(0, Date.parse(card.first_review_at) - Date.now()), locale);
  }
</script>

<div class="add">
  <form onsubmit={submit}>
    <input
      bind:this={input}
      bind:value={text}
      maxlength="500"
      enterkeyhint="go"
      autocapitalize="off"
      autocomplete="off"
      placeholder={t(locale, "add_placeholder", { source: langPair.source, target: langPair.target })}
      aria-label={t(locale, "add_placeholder", { source: langPair.source, target: langPair.target })}
    />
    <button type="submit" disabled={busy || text.trim() === ""}>{t(locale, "add_translate")}</button>
  </form>

  {#if error}
    <p class="error" role="alert">{error}</p>
  {/if}

  {#if translation !== null}
    <section class="result">
      <p class="source">
        {translation.source_text}
        <span class="hint">{translation.source_lang} → {translation.target_lang}</span>
      </p>
      <p class="hint">{t(locale, "add_choose")}</p>
      {#each translation.options as option, index (index)}
        <button class="option" disabled={busy} onclick={() => void save(index)}>{option}</button>
      {/each}
    </section>
  {/if}

  {#if saved.length > 0}
    <section class="saved" aria-live="polite">
      <p>✓ {t(locale, "add_saved", { source: saved[0]!.source_text, target: saved[0]!.target_text })}</p>
      <p class="hint">{t(locale, "add_first_review", { in: firstReviewIn(saved[0]!) })}</p>
      {#each saved.slice(1) as card (card.first_review_at + card.source_text)}
        <p class="hint">{card.source_text} — {card.target_text}</p>
      {/each}
    </section>
  {/if}

  <section class="import">
    <input
      bind:this={filePicker}
      type="file"
      accept=".csv,.tsv,.txt,text/csv,text/plain"
      hidden
      onchange={(event) => void importFile(event)}
    />
    <button class="secondary" disabled={busy || importing} onclick={() => filePicker?.click()}>
      {importing ? t(locale, "add_importing") : t(locale, "add_import")}
    </button>
    {#if importError}
      <p class="error" role="alert">{importError}</p>
    {:else if imported !== null}
      <div class="saved" aria-live="polite">
        <p>✓ {importSummary(imported)}</p>
        {#if imported.added > 0}
          <p class="hint">{t(locale, "add_first_review", { in: firstReviewIn(imported) })}</p>
        {/if}
      </div>
    {:else}
      <p class="hint">{t(locale, "add_import_hint")}</p>
    {/if}
  </section>
</div>

<style>
  .add {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  form {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  input {
    width: 100%;
    font: inherit;
    font-size: 18px;
    padding: 14px 16px;
    border: 1px solid var(--hint);
    border-radius: var(--radius);
    background: var(--bg-secondary);
    color: var(--text);
  }

  .result,
  .saved {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  p {
    margin: 0;
  }

  .source {
    font-size: 22px;
    font-weight: 600;
  }

  .source .hint {
    font-weight: normal;
    margin-left: 6px;
  }

  .option {
    text-align: left;
    background: var(--bg-secondary);
    color: var(--text);
    font-size: 18px;
  }

  .saved {
    padding: 12px 16px;
    border-radius: var(--radius);
    background: var(--bg-secondary);
  }

  .import {
    margin-top: auto;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  .secondary {
    background: var(--bg-secondary);
    color: var(--text);
  }

  .error {
    color: var(--destructive);
    font-size: 14px;
  }
</style>
