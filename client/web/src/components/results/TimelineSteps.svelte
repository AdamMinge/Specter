<script lang="ts">
  // The steps of a test in their order, under the cases they belong to. The dialog around it has the arrow keys.
  import { type Case, isProblem, type Placed } from '../../lib/reported'
  import { offset } from '../../lib/format'
  import Icon from '../icons/Icon.svelte'
  import type { IconName } from '../icons/icons'
  import VirtualList from '../ui/VirtualList.svelte'

  let { cases, chosen, begin, onchoose }: { cases: Case[]; chosen: number; /** When the test began. */ begin: number; onchoose: (at: number) => void } = $props()

  type Row = { key: string; name: string; problems: number; placed?: undefined } | { key: string; name: string; placed: Placed }
  const ROW = 26
  const ICONS: Record<string, IconName> = {
    pass: 'check', fail: 'x', error: 'alert', section: 'chevron-right', screenshot: 'camera', log: 'review', app: 'window', output: 'terminal',
  }
  const WORDS: Record<string, string> = { pass: 'Passed', fail: 'Failed', error: 'Error' }

  const rows = $derived(
    cases.flatMap((one, i): Row[] => [
      ...(one.name ? [{ key: `case ${i}`, name: one.name, problems: one.problems }] : []),
      ...one.entries.map((placed) => ({ key: String(placed.at), name: one.name, placed })),
    ]),
  )
  let list = $state<VirtualList<Row>>()
  $effect(() => {
    const at = rows.findIndex((row) => row.placed?.at === chosen)
    if (rows[at - 1] && !rows[at - 1].placed) list?.show(at - 1) // with the name of its case
    list?.show(at)
  })
</script>

<div class="steps" role="listbox" tabindex="0" aria-label="Steps" aria-activedescendant="entry-{chosen}" data-autofocus>
  <VirtualList items={rows} height={ROW} key={(row) => row.key} bind:this={list}>
    {#snippet row(row: Row)}
      {#if row.placed}
        {@const { entry, at } = row.placed}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_interactive_supports_focus (the dialog takes the keys) -->
        <div id="entry-{at}" class="row {entry.kind}" class:inside={row.name} class:selected={at === chosen} role="option" aria-selected={at === chosen} onclick={() => onchoose(at)}>
          <span class="mark">{#if ICONS[entry.kind]}<Icon name={ICONS[entry.kind]} size={12} title={WORDS[entry.kind]} />{/if}</span>
          <span class="text ellipsis" title={entry.text}>{#if row.name}<span class="visually-hidden">{row.name}: </span>{/if}{entry.text.trim()}{#if entry.kind === 'step' && entry.detail}{' '}<span class="arguments">{entry.detail}</span>{/if}</span>
          <span class="t">{offset(entry.t - begin)}</span>
        </div>
      {:else if row.placed === undefined}
        <div class="case" class:bad={row.problems > 0} role="presentation"><span class="ellipsis">{row.name}</span>{#if row.problems > 0}<Icon name="x" size={12} />{/if}</div>
      {/if}
    {/snippet}
  </VirtualList>
</div>

<style>
  .steps {
    display: flex;
    width: 100%;
    min-height: 0;
    background: var(--surface);
  }
  .steps:focus-visible {
    outline-offset: -2px;
  }
  .row,
  .case {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    height: 26px;
    padding: 0 var(--space-3);
    font-size: var(--text-s);
  }
  .row {
    cursor: pointer;
  }
  .row:hover {
    background: var(--hover-bg);
  }
  .row.selected {
    background: var(--accent-soft);
    box-shadow: inset 2px 0 0 var(--accent);
  }
  .row.inside {
    padding-left: var(--space-6);
  }
  .case {
    font-weight: 650;
  }
  .case.bad,
  .fail,
  .error {
    color: var(--tone-bad-fg);
  }
  .mark {
    flex: none;
    width: 12px;
    color: var(--text-muted);
  }
  .fail .mark,
  .error .mark {
    color: inherit;
  }
  .pass .mark {
    color: var(--tone-done-fg);
  }
  .section .text {
    font-weight: 650;
  }
  .step .text {
    font-family: var(--font-mono);
    font-size: 0.95em;
  }
  .arguments {
    margin-left: var(--space-1);
    color: var(--code-string);
  }
  .text {
    flex: 1;
    min-width: 0;
  }
  .t {
    flex: none;
    color: var(--text-muted);
    font-size: var(--text-xs);
    font-variant-numeric: tabular-nums;
  }
</style>
