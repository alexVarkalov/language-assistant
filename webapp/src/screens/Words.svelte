<script lang="ts">
  import { untrack } from "svelte";

  import { ApiError, type Api } from "../lib/api";
  import { formatInterval, t } from "../lib/i18n";
  import { hapticSuccess } from "../lib/telegram";
  import type { Locale, Wordbank, WordbankAddResult, WordbankTopic } from "../lib/types";

  interface Props {
    api: Api;
    locale: Locale;
    // The tab is showing: the wordbank is fetched the first time it is (and its progress refreshed after).
    active: boolean;
    // The session is gone (installed app only): the parent shows the login screen.
    onauthlost?: () => void;
  }

  let { api, locale, active, onauthlost }: Props = $props();

  // Where the user is: a book's sections, a section's topics, or one topic. Several books (a topic
  // dictionary plus Goethe A1/A2/B1) start at the book list, one book at its sections — as /wordbank does.
  type View =
    | { kind: "books" }
    | { kind: "sections"; book: number }
    | { kind: "topics"; book: number; section: number }
    | { kind: "topic"; number: number };

  let wordbank = $state<Wordbank | null>(null);
  let stack = $state<View[]>([]);
  let topic = $state<WordbankTopic | null>(null);
  let result = $state<WordbankAddResult | null>(null);
  let busy = $state(false);
  let error = $state("");

  const view = $derived<View | null>(stack.at(-1) ?? null);

  // First showing: load (once; a failure offers Retry). Later showings: refresh the progress quietly,
  // since words saved on the Add tab or in the chat count too.
  let requested = false;
  $effect(() => {
    if (!active) return;
    untrack(() => {
      if (!requested) {
        requested = true;
        void load();
      } else if (wordbank !== null && !busy) {
        api.wordbank().then((fresh) => (wordbank = fresh), () => {});
      }
    });
  });

  function fail(failure: unknown): void {
    if (failure instanceof ApiError && failure.status === 401 && onauthlost) {
      onauthlost();
      return;
    }
    error = failure instanceof ApiError && failure.code === "wordbank_disabled"
      ? t(locale, "words_unavailable")
      : `${t(locale, "error_generic")} ${failure instanceof Error ? failure.message : String(failure)}`;
  }

  async function load(): Promise<void> {
    busy = true;
    error = "";
    try {
      wordbank = await api.wordbank();
      if (stack.length === 0) stack = [wordbank.books.length > 1 ? { kind: "books" } : { kind: "sections", book: 0 }];
    } catch (failure) {
      fail(failure);
    } finally {
      busy = false;
    }
  }

  function open(next: View): void {
    stack = [...stack, next];
    result = null;
    error = "";
    window.scrollTo(0, 0);
    if (next.kind === "topic") void loadTopic(next.number);
  }

  function back(): void {
    stack = stack.slice(0, -1);
    topic = null;
    result = null;
    error = "";
    window.scrollTo(0, 0);
  }

  async function loadTopic(number: number): Promise<void> {
    topic = null;
    busy = true;
    try {
      topic = await api.wordbankTopic(number);
    } catch (failure) {
      fail(failure);
    } finally {
      busy = false;
    }
  }

  async function addAll(): Promise<void> {
    if (topic === null || busy) return;
    busy = true;
    error = "";
    try {
      result = await api.addWordbankTopic(topic.number);
      hapticSuccess();
      // Fresh progress for this topic and the lists behind it.
      [topic, wordbank] = await Promise.all([api.wordbankTopic(topic.number), api.wordbank()]);
    } catch (failure) {
      fail(failure);
    } finally {
      busy = false;
    }
  }

  function bookTitle(title: string): string {
    return title || t(locale, "words_book_default");
  }

  function sum(numbers: number[]): number {
    return numbers.reduce((total, n) => total + n, 0);
  }
</script>

<div class="words">
  {#if stack.length > 1}
    <button class="link back" onclick={back}>{t(locale, "words_back")}</button>
  {/if}

  {#if error}
    <p class="error" role="alert">{error}</p>
    {#if wordbank === null}
      <button onclick={() => void load()}>{t(locale, "retry")}</button>
    {/if}
  {/if}

  {#if wordbank === null || view === null}
    {#if !error}<p class="hint">{t(locale, "loading")}</p>{/if}
  {:else if view.kind === "books"}
    <h2>{t(locale, "words_books")}</h2>
    {#each wordbank.books as book, index (index)}
      {@const topics = book.sections.flatMap((section) => section.topics)}
      <button class="row" onclick={() => open({ kind: "sections", book: index })}>
        <span>{bookTitle(book.title)}</span>
        <span class="hint">
          {t(locale, "words_progress", {
            added: sum(topics.map((x) => x.added_count)),
            total: sum(topics.map((x) => x.word_count)),
          })}
        </span>
      </button>
    {/each}
  {:else if view.kind === "sections"}
    {@const book = wordbank.books[view.book]}
    {#if book}
      <h2>{wordbank.books.length > 1 ? bookTitle(book.title) : t(locale, "words_books")}</h2>
      {#each book.sections as section, index (index)}
        <button class="row" onclick={() => open({ kind: "topics", book: view.book, section: index })}>
          <span>{section.title}</span>
          <span class="hint">
            {t(locale, "words_progress", {
              added: sum(section.topics.map((x) => x.added_count)),
              total: sum(section.topics.map((x) => x.word_count)),
            })}
          </span>
        </button>
      {/each}
    {/if}
  {:else if view.kind === "topics"}
    {@const section = wordbank.books[view.book]?.sections[view.section]}
    {#if section}
      <h2>{section.title}</h2>
      {#each section.topics as item (item.number)}
        <button class="row" onclick={() => open({ kind: "topic", number: item.number })}>
          <span>{item.title}</span>
          <span class="hint" class:complete={item.added_count >= item.word_count}>
            {item.added_count >= item.word_count ? "✓ " : ""}{t(locale, "words_progress", {
              added: item.added_count,
              total: item.word_count,
            })}
          </span>
        </button>
      {/each}
    {/if}
  {:else if topic !== null}
    {@const remaining = topic.words.length - topic.added_count}
    <h2>{topic.title}</h2>
    <p class="hint">
      {topic.added_count > 0
        ? t(locale, "words_in_cards", { added: topic.added_count, total: topic.words.length })
        : t(locale, "words_count", { n: topic.words.length })}
    </p>

    {#if result !== null}
      <section class="result" aria-live="polite">
        <p>✓ {t(locale, "words_added", { added: result.added, skipped: result.skipped })}</p>
        {#if result.enriched > 0}<p class="hint">{t(locale, "words_enriched", { n: result.enriched })}</p>{/if}
        {#if result.folded > 0}<p class="hint">{t(locale, "words_folded", { n: result.folded })}</p>{/if}
        {#if result.added > 0}
          <p class="hint">
            {t(locale, "add_first_review", {
              in: formatInterval(Math.max(0, Date.parse(result.first_review_at) - Date.now()), locale),
            })}
          </p>
        {/if}
      </section>
    {:else if remaining > 0}
      <button disabled={busy} onclick={() => void addAll()}>
        {topic.added_count > 0
          ? t(locale, "words_add_rest", { n: remaining })
          : t(locale, "words_add_all", { n: topic.words.length })}
      </button>
    {:else}
      <p class="hint">{t(locale, "words_all_added")}</p>
    {/if}

    <ul>
      {#each topic.words as word, index (index)}
        <li><span>{word.foreign}</span><span class="hint">{word.ru}</span></li>
      {/each}
    </ul>
  {:else if !error}
    <p class="hint">{t(locale, "loading")}</p>
  {/if}
</div>

<style>
  .words {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  h2 {
    margin: 4px 0 8px;
    font-size: 22px;
  }

  p {
    margin: 0;
  }

  .back {
    align-self: flex-start;
    padding: 4px 0;
  }

  .row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 12px;
    text-align: left;
    background: var(--bg-secondary);
    color: var(--text);
  }

  .row .hint {
    flex-shrink: 0;
  }

  .row .complete {
    color: var(--button);
  }

  .result {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 12px 16px;
    border-radius: var(--radius);
    background: var(--bg-secondary);
  }

  ul {
    list-style: none;
    margin: 8px 0 0;
    padding: 0;
  }

  li {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 0;
    border-bottom: 1px solid var(--bg-secondary);
  }

  li .hint {
    text-align: right;
  }

  .error {
    color: var(--destructive);
    font-size: 14px;
  }
</style>
