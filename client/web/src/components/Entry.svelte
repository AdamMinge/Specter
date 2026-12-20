<script lang="ts">
  // One thing a script reported: a check, a step, a message, a picture, or a line it printed.
  import type { Snippet } from 'svelte'
  import { levelOf } from '../lib/format'
  import { readable } from '../lib/query'
  import { ui } from '../lib/ui.svelte'
  import Detail from './Detail.svelte'
  import Icon from './icons/Icon.svelte'
  import type { IconName } from './icons/icons'
  import Place from './Place.svelte'

  let {
    kind,
    text,
    detail = '',
    file = '',
    line = 0,
    when,
    image = null,
    onshow,
    children,
  }: {
    kind: string
    text: string
    detail?: string
    file?: string
    line?: number
    when: string
    image?: string | null
    /** Show how the application looked then; for a step, whose picture would be in the way here. */
    onshow?: () => void
    /** What can be done about it. */
    children?: Snippet
  } = $props()

  /** The picture could not be loaded. */
  let gone = $state(false)

  const ICONS: Record<string, IconName> = {
    pass: 'check',
    fail: 'x',
    error: 'alert',
    result: 'alert',
    section: 'chevron-right',
    screenshot: 'camera',
    step: 'dot',
    log: 'review',
    info: 'dot',
    assistant: 'assistant',
    app: 'window',
  }
  const WORDS: Record<string, string> = { pass: 'Passed', fail: 'Failed', error: 'Error', result: 'Problem' }
  /** What went wrong is told in words; what a script printed stays as it is. */
  const told = $derived(['fail', 'error', 'result'].includes(kind) ? readable(text) : text)
</script>

<div class="entry {kind}">
  <time>{when}</time>
  <span class="mark">{#if ICONS[kind]}<Icon name={ICONS[kind]} size={12} title={WORDS[kind]} />{/if}</span>
  <div class="what">
    <span class="text">{told}</span>
    {#if kind === 'app'}<span class="level {levelOf(detail)}">{detail}</span>
    {:else if kind === 'step' && detail && !detail.includes('\n')}<span class="text inline">{detail}</span>
    {:else if detail}<Detail text={detail} />{/if}
    {#if image && gone}<p class="gone">This picture is not kept any more.</p>
    {:else if image}
      <button class="picture" type="button" title="Show it large" onclick={() => (ui.picture = { url: image, title: text })}><img src={image} alt="Picture: {text}" loading="lazy" onerror={() => (gone = true)} /></button>
    {/if}
    {@render children?.()}
  </div>
  <span class="place">
    {#if onshow}<button class="look" type="button" aria-label="Show the picture of {text}" title="Show its picture in the timeline" onclick={onshow}><Icon name="camera" size={12} /></button>{/if}
    {#if file}<Place {file} {line} />{/if}
  </span>
</div>

<style>
  .entry {
    display: grid;
    grid-template-columns: auto 14px minmax(0, 1fr) auto;
    gap: 0 var(--space-2);
    align-items: baseline;
    padding: 2px var(--space-3);
    font-size: var(--text-s);
    content-visibility: auto;
    contain-intrinsic-size: auto 22px;
  }
  .entry:hover {
    background: var(--hover-bg);
  }
  time {
    color: var(--text-muted);
    font-size: var(--text-xs);
    font-variant-numeric: tabular-nums;
  }
  .text {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
  .gone {
    color: var(--text-muted);
    font-size: var(--text-xs);
  }
  .mark {
    color: var(--text-muted);
  }
  .stdout .text,
  .stderr .text,
  .step .text {
    font-family: var(--font-mono);
    font-size: 0.95em;
  }
  .step .text,
  .info .text {
    color: var(--text-muted);
  }
  .step .inline {
    margin-left: var(--space-2);
    color: var(--code-string);
  }
  .assistant .mark {
    color: var(--accent);
  }
  .level {
    margin-left: var(--space-2);
    color: var(--text-muted);
    font-size: var(--text-xs);
  }
  .level.warning {
    color: var(--tone-attention-fg);
  }
  .level.error,
  .level.critical,
  .level.fatal {
    color: var(--tone-bad-fg);
  }
  .section {
    margin-top: var(--space-2);
  }
  .section .text {
    font-weight: 650;
  }
  .pass .mark {
    color: var(--tone-done-fg);
  }
  .fail .mark,
  .fail .text,
  .error .mark,
  .error .text,
  .result .mark,
  .result .text,
  .stderr .text {
    color: var(--tone-bad-fg);
  }
  .place {
    display: inline-flex;
    gap: var(--space-2);
    align-items: center;
  }
  .look {
    display: inline-grid;
    padding: 0 2px;
    border: 0;
    background: none;
    color: var(--text-muted);
    cursor: pointer;
  }
  .look:hover {
    color: var(--accent);
  }
  .picture {
    display: block;
    padding: 0;
    border: 0;
    background: none;
    cursor: zoom-in;
  }
  .picture img {
    display: block;
    max-width: min(28rem, 100%);
    max-height: 14rem;
    margin: var(--space-1) 0 var(--space-2);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-s);
  }
</style>
