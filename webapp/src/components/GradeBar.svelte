<script lang="ts">
  import { t } from "../lib/i18n";
  import type { Locale, Quality } from "../lib/types";

  interface Props {
    locale: Locale;
    enabled: boolean;
    knownEnabled: boolean;
    ongrade: (quality: Quality) => void;
    onknown: () => void;
  }

  let { locale, enabled, knownEnabled, ongrade, onknown }: Props = $props();
</script>

<div class="bar">
  <button class="again" disabled={!enabled} onclick={() => ongrade(0)}>{t(locale, "again")}</button>
  <button class="good" disabled={!enabled} onclick={() => ongrade(3)}>{t(locale, "good")}</button>
  <button class="easy" disabled={!enabled} onclick={() => ongrade(5)}>{t(locale, "easy")}</button>
  <!-- On its own row and styled as secondary, so it is not hit instead of Easy. -->
  <button class="known" disabled={!knownEnabled} onclick={onknown}>{t(locale, "know_it")}</button>
</div>

<style>
  .bar {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
    padding-top: 16px;
  }

  .again {
    background: var(--destructive);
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
