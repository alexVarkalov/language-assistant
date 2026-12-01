<script lang="ts">
  import { t } from "../lib/i18n";
  import type { Locale } from "../lib/types";

  // `onlogout` only in the installed app: there the user may have signed in with the wrong account.
  let { locale, onlogout }: { locale: Locale; onlogout?: () => void } = $props();
</script>

<div class="centered">
  <p>{t(locale, "blocked")}</p>
  {#if onlogout}
    <button class="link" onclick={onlogout}>{t(locale, "logout")}</button>
  {/if}
</div>
