<script lang="ts">
  // A file was changed elsewhere while its text here is not saved: what differs, and which of both is to be kept.
  import { compare, shorten } from '../../lib/diff'
  import type { Conflict } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'

  let { conflict }: { conflict: Conflict } = $props()

  const MOST = 500 // lines that are shown: more is nothing to look through here
  const lines = $derived(shorten(compare(conflict.theirs, conflict.mine)))
  const MARK = { same: '', first: '−', second: '+' }
  const WORD = { same: '', first: 'On the disk: ', second: 'In the editor: ' }
</script>

<Dialog
  title="{conflict.name} was changed elsewhere"
  submit={conflict.saving ? 'Keep mine and save it' : 'Keep mine'}
  also={{ label: 'Take the one on the disk', run: () => conflict.answer('theirs') }}
  broad
  onsubmit={() => conflict.answer('mine')}
  onclose={() => conflict.answer(null)}
>
  <p>Another program, or a saved recording, has changed this file. The text in the editor is not saved.</p>
  <p class="legend small"><span class="first">− on the disk</span> <span class="second">+ in the editor</span></p>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex (it scrolls, also with the keys) -->
  <div class="lines mono" role="group" aria-label="What differs" tabindex="0">
    {#each lines.slice(0, MOST) as line, i (i)}
      {#if line}
        <div class={line.kind}><span class="at" aria-hidden="true">{line.at}</span><span class="mark" aria-hidden="true">{MARK[line.kind]}</span><span class="visually-hidden">{WORD[line.kind]}</span><code>{line.text}</code></div>
      {:else}<div class="between" aria-hidden="true">…</div>{/if}
    {/each}
    {#if lines.length > MOST}<div class="between">and {lines.length - MOST} more lines</div>{/if}
  </div>
</Dialog>

<style>
  .small {
    font-size: var(--text-s);
  }
  .legend {
    display: flex;
    gap: var(--space-4);
  }
  .legend .first,
  .first .mark {
    color: var(--tone-bad-fg);
  }
  .legend .second,
  .second .mark {
    color: var(--tone-done-fg);
  }
  .lines {
    max-height: 50vh;
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius-s);
    background: var(--surface-inset);
    font-size: var(--text-s);
  }
  .lines > div {
    display: flex;
    min-width: max-content;
    padding-right: var(--space-3);
  }
  .at {
    flex: none;
    width: 3.5rem;
    padding-right: var(--space-2);
    color: var(--text-muted);
    text-align: right;
    user-select: none;
  }
  .mark {
    flex: none;
    width: 1.25rem;
    user-select: none;
  }
  code {
    font: inherit;
    white-space: pre;
  }
  .lines > .first {
    background: var(--tone-bad-bg);
  }
  .lines > .second {
    background: var(--tone-done-bg);
  }
  .between {
    padding-left: 3.5rem;
    color: var(--text-muted);
  }
</style>
