<script lang="ts">
  // One thing that went wrong in a test, with all that belongs to it: what, where, how it looked, and what helps.
  import { resultImageUrl } from '../../lib/api'
  import { readable } from '../../lib/query'
  import { checkOf, isPictureCheck, type Placed } from '../../lib/reported'
  import { ui } from '../../lib/ui.svelte'
  import Detail from '../Detail.svelte'
  import FixObject from '../FixObject.svelte'
  import Icon from '../icons/Icon.svelte'
  import Place from '../Place.svelte'
  import PictureCheck from './PictureCheck.svelte'

  let { run, test, placed, onlook }: { run: string; test: string; placed: Placed; /** Look at it in the timeline, when there is more than this. */ onlook?: () => void } = $props()

  const entry = $derived(placed.entry)
  const text = $derived(readable(entry.text.trimEnd()))
  const url = $derived(entry.image && resultImageUrl(run, entry.image))
  /** The picture could not be loaded. */
  let gone = $state(false)
</script>

<section class="failure" aria-label="What went wrong: {text}">
  <div class="words">
    <p class="text"><Icon name={entry.kind === 'error' ? 'alert' : 'x'} size={14} /> <span>{#if entry.case}<span class="case">{entry.case}:</span>{' '}{/if}{text}</span></p>
    {#if entry.detail}<Detail text={entry.detail} />{/if}
    {#if entry.missing}<FixObject query={entry.missing} {test} />{/if}
    <p class="ways">
      {#if entry.file}<Place file={entry.file} line={entry.line} />{/if}
      {#if onlook}<button class="link" type="button" title="Look at the steps that led to it" onclick={onlook}>Step by step</button>{/if}
    </p>
    {#if isPictureCheck(entry)}<PictureCheck check={checkOf(run, test, placed)} title={text} />{/if}
  </div>
  {#if url && !isPictureCheck(entry)}
    {#if gone}<p class="muted gone">This picture is not kept any more.</p>
    {:else}<button class="picture" type="button" title="Show it large" onclick={() => (ui.picture = { url, title: text })}><img src={url} alt="Picture: {text}" loading="lazy" onerror={() => (gone = true)} /></button>{/if}
  {/if}
</section>

<style>
  .failure {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2) var(--space-4);
    margin: var(--space-1) var(--space-3) var(--space-2) calc(var(--space-3) + 20px);
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--tone-bad-border);
    border-radius: var(--radius-m);
    background: var(--tone-bad-bg);
  }
  .words {
    flex: 1 1 18rem;
    min-width: 0;
  }
  .text {
    display: flex;
    gap: var(--space-2);
    color: var(--tone-bad-fg);
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }
  .text > :global(svg) {
    flex: none;
    margin-top: 2px;
  }
  .case {
    color: var(--text);
  }
  .ways {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: var(--space-3);
    font-size: var(--text-xs);
  }
  .picture {
    flex: 0 1 auto;
    align-self: flex-start;
    min-width: 0;
    padding: 0;
    border: 0;
    background: none;
    cursor: zoom-in;
  }
  .picture img {
    display: block;
    max-width: min(20rem, 100%);
    max-height: 13rem;
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-s);
  }
  .gone {
    font-size: var(--text-xs);
  }
</style>
