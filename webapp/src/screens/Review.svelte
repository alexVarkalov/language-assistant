<script lang="ts">
  import Card from "../components/Card.svelte";
  import GradeBar from "../components/GradeBar.svelte";
  import { ApiError, type Api } from "../lib/api";
  import { t } from "../lib/i18n";
  import * as rs from "../lib/reviewState";
  import { createSpeaker } from "../lib/speaker";
  import { haptic, hapticSuccess } from "../lib/telegram";
  import type { Locale, Quality, QueueCard } from "../lib/types";

  interface Props {
    api: Api;
    locale: Locale;
    cards: QueueCard[];
    totalDue: number;
    ondone: (graded: number, nextReviewAt: string | null) => void;
  }

  let { api, locale, cards, totalDue, ondone }: Props = $props();

  // The parent remounts this screen for every new queue, so capturing the initial props is intended.
  // svelte-ignore state_referenced_locally
  let review = $state<rs.ReviewState>(rs.load(cards, totalDue));
  const card = $derived(rs.current(review));
  const progress = $derived(rs.progress(review));

  // svelte-ignore state_referenced_locally
  const speaker = createSpeaker(api);
  let speaking = $state(false);
  let speakFailed = $state<number | null>(null);
  // The speaker sits on the face showing the foreign word: on the front at once, on the back once revealed.
  const canSpeak = $derived(
    card !== null && (card.speak === "prompt" || (card.speak === "answer" && review.phase !== "prompt")),
  );

  $effect(() => () => speaker.dispose());

  async function onSpeak(): Promise<void> {
    if (card === null || speaking) return;
    const id = card.id;
    speaking = true;
    haptic("light");
    try {
      await speaker.play(id);
      speakFailed = null;
    } catch {
      speakFailed = id;
    } finally {
      speaking = false;
    }
  }

  // How long "Marked as known · Undo" stays up.
  const UNDO_MS = 5000;
  const undoId = $derived(review.undoable?.id ?? null);
  let undoing = $state(false);

  $effect(() => {
    if (rs.finished(review)) ondone(review.graded, review.lastNextReviewAt);
  });

  // Keyed on the card id only, so revealing or grading the next card does not restart the countdown.
  $effect(() => {
    const pending = undoId;
    if (pending === null) return;
    const timer = setTimeout(() => {
      if (review.undoable?.id === pending) review = rs.clearUndo(review);
    }, UNDO_MS);
    return () => clearTimeout(timer);
  });

  function onReveal(): void {
    haptic("light");
    review = rs.reveal(review);
  }

  async function onGrade(quality: Quality): Promise<void> {
    if (card === null || review.phase !== "answer") return;
    haptic("medium");
    review = rs.startGrading(review);
    try {
      const result = await api.grade(card.id, quality);
      hapticSuccess();
      review = rs.gradeSucceeded(review, result.next_review_at);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        review = rs.skipCurrent(review);
        return;
      }
      review = rs.gradeFailed(review, error instanceof Error ? error.message : String(error));
    }
  }

  async function onKnown(): Promise<void> {
    if (card === null || (review.phase !== "prompt" && review.phase !== "answer")) return;
    const previous = review.phase;
    haptic("medium");
    review = rs.startMarkingKnown(review);
    try {
      await api.markKnown(card.id);
      hapticSuccess();
      review = rs.knownSucceeded(review);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        review = rs.skipCurrent(review);
        return;
      }
      review = rs.knownFailed(review, previous, error instanceof Error ? error.message : String(error));
    }
  }

  async function onUndo(): Promise<void> {
    const undoable = review.undoable;
    if (undoable === null || undoing) return;
    undoing = true;
    haptic("light");
    try {
      await api.unmarkKnown(undoable.id);
      // The user may have moved on to grading the next card meanwhile; only rewind if still offered.
      if (review.undoable?.id === undoable.id) review = rs.undoKnown(review);
    } catch (error) {
      review = { ...rs.clearUndo(review), error: error instanceof Error ? error.message : String(error) };
    } finally {
      undoing = false;
    }
  }
</script>

{#if card !== null}
  <header>
    <span class="hint">{t(locale, "progress", { done: progress.done, total: progress.total })}</span>
  </header>

  <!-- Keyed so each card mounts fresh on its front face: a reused instance would animate the previous
       card's un-flip while already showing the next card's answer text. -->
  <div class="stage">
    {#key card.id}
      <Card {card} revealed={review.phase !== "prompt"} {locale} onreveal={onReveal} />
    {/key}
    {#if canSpeak}
      <button
        class="speak"
        class:failed={speakFailed === card.id}
        disabled={speaking}
        aria-label={t(locale, "listen")}
        onclick={onSpeak}>{speakFailed === card.id ? "🔇" : "🔊"}</button
      >
    {/if}
  </div>

  {#if review.error !== null}
    <p class="error">{review.error}</p>
  {/if}

  <GradeBar
    {locale}
    enabled={review.phase === "answer"}
    previews={card.previews}
    knownEnabled={review.phase === "prompt" || review.phase === "answer"}
    ongrade={onGrade}
    onknown={onKnown}
  />
{/if}

{#if review.undoable !== null}
  <div class="toast" role="status">
    <span>{t(locale, "marked_known")}</span>
    <button class="undo" disabled={undoing} onclick={onUndo}>{t(locale, "undo")}</button>
  </div>
{/if}

<style>
  header {
    display: flex;
    justify-content: center;
    padding-bottom: 12px;
  }

  .stage {
    flex: 1;
    position: relative;
    display: flex;
  }

  .speak {
    position: absolute;
    top: 10px;
    right: 10px;
    width: 44px;
    height: 44px;
    padding: 0;
    border-radius: 50%;
    background: var(--bg);
    color: var(--text);
    font-size: 20px;
    line-height: 44px;
  }

  .speak.failed {
    opacity: 0.6;
  }

  .toast {
    position: fixed;
    left: 16px;
    right: 16px;
    top: 12px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 8px 8px 8px 16px;
    border-radius: var(--radius);
    background: var(--text);
    color: var(--bg);
    font-size: 15px;
    box-shadow: 0 4px 16px rgb(0 0 0 / 0.2);
  }

  .undo {
    padding: 8px 14px;
    background: transparent;
    color: var(--bg);
    font-weight: 600;
  }

  .error {
    color: var(--destructive);
    text-align: center;
    font-size: 14px;
  }
</style>
