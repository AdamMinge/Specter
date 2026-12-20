<script lang="ts">
  import type { Snippet } from 'svelte'
  import type { Tone } from '../../lib/types'
  import Icon from '../icons/Icon.svelte'
  import type { IconName } from '../icons/icons'

  /**
   * A status pill: tinted background, coloured text and a dot (or an icon). "Needs you" pulses gently; `pulse={false}`
   * stills it where the badge tells history (fix rounds) rather than something waiting now.
   */
  let {
    tone,
    icon,
    title,
    pulse = true,
    children,
  }: { tone: Tone; icon?: IconName; title?: string; pulse?: boolean; children: Snippet } = $props()
</script>

<span class="badge {tone}" {title}>
  {#if icon}
    <Icon name={icon} size={12} />
  {:else}
    <span class="dot" class:pulse={pulse && tone === 'attention'} aria-hidden="true"></span>
  {/if}
  <span class="label">{@render children()}</span>
</span>

<style>
  /* In a narrow place the text ellipsizes on one line; the dot stays. */
  .badge {
    max-width: 100%;
  }
  .label {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .dot {
    width: 6px;
    height: 6px;
    flex: none;
    border-radius: 50%;
    background: currentColor;
  }
</style>
