<script lang="ts">
  import { t } from "../lib/i18n";
  import type { Locale, QueueCard } from "../lib/types";

  interface Props {
    card: QueueCard;
    revealed: boolean;
    locale: Locale;
    onreveal: () => void;
  }

  let { card, revealed, locale, onreveal }: Props = $props();
</script>

<button class="card" class:revealed onclick={onreveal} disabled={revealed} aria-live="polite">
  <div class="face front">
    <span class="lang">{card.prompt_lang}</span>
    <span class="word">{card.prompt_text}</span>
    <span class="hint">{t(locale, "tap_to_reveal")}</span>
  </div>
  <div class="face back">
    <span class="lang">{card.answer_lang}</span>
    <span class="word">{card.answer_text}</span>
    <span class="hint">{card.prompt_text}</span>
    {#if card.details}
      <div class="details">
        {#if card.details.grammar}
          <span class="grammar">{card.details.grammar}</span>
        {/if}
        {#if card.details.regional}
          <span class="regional">{card.details.regional}</span>
        {/if}
        {#if card.details.example}
          <span class="example">{card.details.example}</span>
          {#if card.details.example_translation}
            <span class="example-translation">{card.details.example_translation}</span>
          {/if}
        {/if}
      </div>
    {/if}
  </div>
</button>

<style>
  .card {
    flex: 1;
    position: relative;
    width: 100%;
    min-height: 160px; /* lower, and a short screen scrolls to reach the grade buttons */
    padding: 0;
    background: transparent;
    color: inherit;
    perspective: 1200px;
    opacity: 1;
  }

  .card:disabled {
    opacity: 1;
  }

  .face {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 12px;
    padding: 24px;
    border-radius: var(--radius);
    background: var(--bg-secondary);
    backface-visibility: hidden;
    overflow-y: auto; /* a long example on the back scrolls instead of spilling over the buttons */
    transition: transform 0.45s ease;
  }

  .front {
    transform: rotateY(0deg);
  }

  .back {
    transform: rotateY(180deg);
  }

  .revealed .front {
    transform: rotateY(-180deg);
  }

  .revealed .back {
    transform: rotateY(0deg);
  }

  .lang {
    font-size: 12px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--hint);
  }

  .word {
    font-size: 32px;
    font-weight: 600;
    line-height: 1.2;
    overflow-wrap: anywhere;
  }

  .details {
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-width: 100%;
    margin-top: 4px;
    padding-top: 12px;
    border-top: 1px solid color-mix(in srgb, var(--hint) 30%, transparent);
    text-align: center;
  }

  .grammar {
    font-size: 16px;
    font-weight: 500;
  }

  .regional {
    font-size: 13px;
    color: var(--hint);
  }

  .example {
    font-size: 15px;
    font-style: italic;
    line-height: 1.35;
    overflow-wrap: anywhere;
  }

  .example-translation {
    font-size: 14px;
    line-height: 1.35;
    color: var(--hint);
    overflow-wrap: anywhere;
  }
</style>
