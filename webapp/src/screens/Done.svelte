<script lang="ts">
  import { formatDateTime, t } from "../lib/i18n";
  import { getWebApp } from "../lib/telegram";
  import type { Locale } from "../lib/types";

  interface Props {
    locale: Locale;
    timezone: string;
    graded: number;
    nextReviewAt: string | null;
    canLoadMore: boolean;
    onloadmore: () => void;
    // Installed app only (outside Telegram there is nothing to close): reload the queue / sign out.
    onrefresh?: () => void;
    onlogout?: () => void;
    logoutLabel?: string;
    // Other language pairs of the installed app that have cards due: a button each to switch to it.
    others?: { label: string; count: number; open: () => void }[];
  }

  let {
    locale,
    timezone,
    graded,
    nextReviewAt,
    canLoadMore,
    onloadmore,
    onrefresh,
    onlogout,
    logoutLabel,
    others = [],
  }: Props = $props();
</script>

<div class="centered">
  <h1>{t(locale, "done_title")}</h1>
  {#if graded > 0}
    <p>{t(locale, "done_body", { count: graded })}</p>
  {/if}
  {#if nextReviewAt !== null}
    <p class="hint">{t(locale, "done_next", { when: formatDateTime(nextReviewAt, timezone, locale) })}</p>
  {:else}
    <p class="hint">{t(locale, "done_none")}</p>
  {/if}
  {#each others as other (other.label)}
    <button onclick={other.open}>{t(locale, "done_other", { label: other.label, count: other.count })}</button>
  {/each}
  {#if canLoadMore}
    <button onclick={onloadmore}>{t(locale, "load_more")}</button>
  {:else if onrefresh}
    <button onclick={onrefresh}>{t(locale, "refresh")}</button>
  {:else}
    <button onclick={() => getWebApp()?.close()}>{t(locale, "close")}</button>
  {/if}
  {#if onlogout}
    <button class="link" onclick={onlogout}>{logoutLabel ?? t(locale, "logout")}</button>
  {/if}
</div>

<style>
  h1 {
    margin: 0;
    font-size: 28px;
  }
</style>
