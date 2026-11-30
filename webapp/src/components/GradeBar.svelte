<script lang="ts">
  import { formatInterval, t, type MessageKey } from "../lib/i18n";
  import type { Locale, Quality, QueueCard } from "../lib/types";

  interface Props {
    locale: Locale;
    enabled: boolean;
    knownEnabled: boolean;
    previews: QueueCard["previews"];
    ongrade: (quality: Quality) => void;
    onknown: () => void;
  }

  let { locale, enabled, knownEnabled, previews, ongrade, onknown }: Props = $props();

  const GRADES: { quality: Quality; label: MessageKey; className: string }[] = [
    { quality: 0, label: "again", className: "again" },
    { quality: 2, label: "hard", className: "hard" },
    { quality: 3, label: "good", className: "good" },
    { quality: 5, label: "easy", className: "easy" },
  ];

  // Measured when the buttons appear (on reveal), not when the queue loaded: close enough for a label.
  function hint(quality: Quality): string | null {
    const iso = previews?.[`${quality}`];
    return iso === undefined ? null : formatInterval(new Date(iso).getTime() - Date.now(), locale);
  }
</script>

<div class="bar">
  {#each GRADES as grade (grade.quality)}
    {@const after = enabled ? hint(grade.quality) : null}
    <button class={grade.className} disabled={!enabled} onclick={() => ongrade(grade.quality)}>
      <span>{t(locale, grade.label)}</span>
      {#if after !== null}<small>{after}</small>{/if}
    </button>
  {/each}
  <!-- On its own row and styled as secondary, so it is not hit instead of Easy. -->
  <button class="known" disabled={!knownEnabled} onclick={onknown}>{t(locale, "know_it")}</button>
</div>

<style>
  .bar {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    padding-top: 16px;
  }

  .bar > button:not(.known) {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 2px;
    padding: 10px 4px;
    min-width: 0;
  }

  small {
    font-size: 12px;
    opacity: 0.8;
  }

  .again {
    background: var(--destructive);
  }

  .hard {
    filter: saturate(0.6) brightness(0.95);
  }

  .easy {
    filter: saturate(0.7) brightness(1.1);
  }

  .known {
    grid-column: 1 / -1;
    background: var(--bg-secondary);
    color: var(--text);
  }
</style>
