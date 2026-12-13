<script lang="ts">
  import { tick, untrack } from "svelte";

  import { ApiError, type Api } from "../lib/api";
  import { applyAnswer, initialProgress, markHints, nextOpen, score, topics, type GapProgress } from "../lib/exerciseRun";
  import { t } from "../lib/i18n";
  import { haptic, hapticSuccess } from "../lib/telegram";
  import type { Exercise, ExerciseAnswerResult, ExerciseList, ExerciseItem, Locale } from "../lib/types";

  interface Props {
    api: Api;
    locale: Locale;
    // The tab is showing: the list is fetched the first time it is (and the results refreshed after).
    active: boolean;
    // The session is gone (installed app only): the parent shows the login screen.
    onauthlost?: () => void;
  }

  let { api, locale, active, onauthlost }: Props = $props();

  let list = $state<ExerciseList | null>(null);
  // Topics first, then a topic's exercises, then one test.
  let topic = $state<string | null>(null);
  // The open test: its sentences, the server's run id, what is typed in each gap and how each gap stands
  // (both indexed by the gap's index in the exercise).
  let exercise = $state<Exercise | null>(null);
  let runId = $state<number | null>(null);
  let typed = $state<string[]>([]);
  let progress = $state<GapProgress[]>([]);
  let finished = $state(false);
  let busy = $state(false);
  let error = $state("");
  const inputs: HTMLInputElement[] = [];

  const topicList = $derived(list === null ? [] : topics(list.exercises));
  const openTopic = $derived(topicList.find((entry) => entry.title === topic) ?? null);
  const total = $derived(progress.length);

  let requested = false;
  $effect(() => {
    if (!active) return;
    untrack(() => {
      if (!requested) {
        requested = true;
        void loadList();
      } else if (list !== null && exercise === null) {
        refreshList();
      }
    });
  });

  function fail(failure: unknown): void {
    if (failure instanceof ApiError && failure.status === 401 && onauthlost) {
      onauthlost();
      return;
    }
    if (failure instanceof ApiError && failure.code === "exercises_disabled") error = t(locale, "tests_unavailable");
    else if (failure instanceof ApiError && failure.code === "gap_settled") error = t(locale, "tests_settled");
    else error = `${t(locale, "error_generic")} ${failure instanceof Error ? failure.message : String(failure)}`;
  }

  async function loadList(): Promise<void> {
    error = "";
    try {
      list = await api.exercises();
    } catch (failure) {
      fail(failure);
    }
  }

  function refreshList(): void {
    api.exercises().then((fresh) => (list = fresh), () => {});
  }

  function openTopicView(title: string): void {
    topic = title;
    error = "";
    window.scrollTo(0, 0);
  }

  async function open(id: string): Promise<void> {
    error = "";
    exercise = null;
    window.scrollTo(0, 0);
    try {
      const [loaded, run] = await Promise.all([api.exercise(id), api.startExercise(id)]);
      exercise = loaded;
      runId = run.run_id;
      typed = Array.from({ length: loaded.gap_count }, () => "");
      progress = initialProgress(loaded.gap_count, loaded.max_tries);
      finished = false;
      inputs.length = 0;
      await tick();
      inputs[0]?.focus();
    } catch (failure) {
      fail(failure);
    }
  }

  function back(): void {
    error = "";
    window.scrollTo(0, 0);
    if (exercise !== null) {
      exercise = null;
      runId = null;
      refreshList();
    } else {
      topic = null;
    }
  }

  // Checks one gap; returns the server's reply, or null when nothing was sent or it failed.
  async function send(gap: number): Promise<ExerciseAnswerResult | null> {
    const given = typed[gap]?.trim() ?? "";
    if (runId === null || given === "" || progress[gap]?.status !== "open") return null;
    try {
      const result = await api.answerExercise(runId, gap, given);
      progress = applyAnswer(progress, result, given);
      if (result.correct) typed[gap] = result.answer ?? given;
      finished = result.finished;
      return result;
    } catch (failure) {
      fail(failure);
      return null;
    }
  }

  // Enter in a gap checks that gap; the sentence's Check button checks each of its filled-in open gaps.
  async function check(gaps: number[]): Promise<void> {
    if (busy) return;
    busy = true;
    error = "";
    const results: ExerciseAnswerResult[] = [];
    try {
      for (const gap of gaps) {
        const result = await send(gap);
        if (result !== null) results.push(result);
      }
    } finally {
      // Before moving the focus: a disabled input cannot take it.
      busy = false;
    }
    if (results.length === 0) return;
    if (results.every((result) => result.correct)) hapticSuccess();
    else haptic("medium");
    await tick();
    // A retry keeps the wrong answer selected, so typing replaces it; otherwise on to the next open gap.
    const retry = results.find((result) => result.status === "retry");
    const next = retry ? retry.gap_index : nextOpen(progress, results.at(-1)!.gap_index);
    if (next !== null) {
      inputs[next]?.focus();
      if (retry) inputs[next]?.select();
    }
  }

  function onKey(event: KeyboardEvent, gap: number): void {
    if (event.key === "Enter") {
      event.preventDefault();
      void check([gap]);
    }
  }

  function sentenceOpen(item: ExerciseItem): boolean {
    return item.gaps.some((gap) => progress[gap]?.status === "open");
  }
</script>

{#snippet text(part: string)}
  {#each markHints(part) as [piece, isHint], index (index)}
    {#if isHint}<span class="base">{piece}</span>{:else}{piece}{/if}
  {/each}
{/snippet}

<div class="tests">
  {#if exercise !== null || topic !== null}
    <button class="link back" onclick={back}>{t(locale, "words_back")}</button>
  {/if}

  {#if error}
    <p class="error" role="alert">{error}</p>
    {#if list === null}
      <button onclick={() => void loadList()}>{t(locale, "retry")}</button>
    {/if}
  {/if}

  {#if exercise !== null}
    <h2>{exercise.title}</h2>
    {#if exercise.instructions}<p>{exercise.instructions}</p>{/if}
    <p class="hint">{t(locale, "tests_rule", { n: exercise.max_tries })}</p>

    <ol>
      {#each exercise.items as item, itemIndex (itemIndex)}
        <li>
          <span class="sentence">
            {@render text(item.parts[0] ?? "")}
            {#each item.gaps as gap, gapNumber (gap)}
              {@const state = progress[gap]}
              <input
                bind:this={inputs[gap]}
                bind:value={typed[gap]}
                class={state?.status}
                class:wrong={state?.status === "open" && state.lastWrong !== null}
                aria-label={t(locale, "tests_answer_label", { n: gap + 1 })}
                autocapitalize="off"
                autocomplete="off"
                autocorrect="off"
                spellcheck="false"
                enterkeyhint="go"
                disabled={state?.status !== "open" || busy}
                size={Math.max(5, (typed[gap]?.length ?? 0) + 1)}
                onkeydown={(event) => onKey(event, gap)}
              />{@render text(item.parts[gapNumber + 1] ?? "")}
            {/each}
            {#if item.hint}<span class="base">({item.hint})</span>{/if}
          </span>
          {#if sentenceOpen(item)}
            <button
              class="check"
              disabled={busy || !item.gaps.some((gap) => progress[gap]?.status === "open" && (typed[gap] ?? "").trim())}
              onclick={() => void check(item.gaps)}
            >
              {t(locale, "tests_check")}
            </button>
          {:else if item.gaps.every((gap) => progress[gap]?.status === "correct")}
            <span class="mark good" aria-hidden="true">✓</span>
          {/if}
          {#each item.gaps as gap (gap)}
            {@const state = progress[gap]}
            {#if state?.status === "open" && state.lastWrong !== null}
              <p class="feedback bad" aria-live="polite">{t(locale, "tests_tries_left", { n: state.triesLeft })}</p>
            {:else if state?.status === "failed"}
              <p class="feedback bad" aria-live="polite">✗ {t(locale, "tests_failed", { answer: state.answer ?? "" })}</p>
            {/if}
          {/each}
        </li>
      {/each}
    </ol>

    {#if finished}
      <section class="result" aria-live="polite">
        <p class="score">{t(locale, "tests_score", { score: score(progress), total })}</p>
        {#if score(progress) === total}<p>{t(locale, "tests_perfect")}</p>{/if}
        <button onclick={() => exercise && void open(exercise.id)}>{t(locale, "tests_again")}</button>
        <button class="secondary" onclick={back}>{t(locale, "words_back")}</button>
      </section>
    {/if}
  {:else if list !== null && openTopic !== null}
    <h2>{openTopic.title}</h2>
    {#each openTopic.exercises as item (item.id)}
      <button class="row" onclick={() => void open(item.id)}>
        <span>{item.title}</span>
        <span class="hint" class:complete={item.best_score !== null && item.best_score >= item.gap_count}>
          {item.best_score === null
            ? t(locale, "tests_items", { n: item.gap_count })
            : t(locale, "tests_best", { score: item.best_score, total: item.gap_count })}
        </span>
      </button>
    {/each}
  {:else if list !== null}
    <h2>{t(locale, "tests_title")}</h2>
    {#if list.exercises.length === 0}
      <p class="hint">{t(locale, "tests_empty")}</p>
    {/if}
    {#each topicList as entry (entry.title)}
      <button class="row" onclick={() => openTopicView(entry.title)}>
        <span>{entry.title}</span>
        <span class="hint" class:complete={entry.done >= entry.exercises.length}>
          {t(locale, "tests_topic_progress", { done: entry.done, total: entry.exercises.length })}
        </span>
      </button>
    {/each}
  {:else if !error}
    <p class="hint">{t(locale, "loading")}</p>
  {/if}
</div>

<style>
  .tests {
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

  ol {
    margin: 8px 0 0;
    padding-left: 24px;
  }

  li {
    padding: 10px 0;
    overflow-wrap: anywhere;
    border-bottom: 1px solid var(--bg-secondary);
    line-height: 2.2;
  }

  .sentence {
    margin-right: 6px;
  }

  input {
    font: inherit;
    max-width: 100%;
    margin: 0 2px;
    padding: 2px 8px;
    border: 2px solid var(--hint);
    border-radius: 8px;
    background: var(--bg);
    color: var(--text);
    line-height: 1.4;
  }

  input:focus {
    outline: none;
    border-color: var(--button);
  }

  input.wrong,
  input.failed {
    border-color: var(--destructive);
  }

  input.correct {
    border-color: #34c759;
    opacity: 1;
  }

  input.failed {
    text-decoration: line-through;
    opacity: 0.7;
  }

  .base {
    color: var(--hint);
    font-style: italic;
  }

  .check {
    padding: 4px 12px;
    font-size: 14px;
    line-height: 1.4;
    vertical-align: middle;
  }

  .mark.good {
    color: #34c759;
    font-weight: 600;
  }

  .feedback {
    line-height: 1.4;
    font-size: 14px;
  }

  .feedback.bad {
    color: var(--destructive);
  }

  .result {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin-top: 8px;
    padding: 12px 16px;
    border-radius: var(--radius);
    background: var(--bg-secondary);
  }

  .score {
    font-size: 20px;
    font-weight: 600;
  }

  .secondary {
    background: var(--bg);
    color: var(--text);
  }

  .error {
    color: var(--destructive);
    font-size: 14px;
  }
</style>
