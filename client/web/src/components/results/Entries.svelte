<script lang="ts">
  // What a test reported in one attempt; its cases can be closed, and those in which nothing failed are.
  import { resultImageUrl } from '../../lib/api'
  import { type Case, casesOf, checkOf, isPictureCheck, isProblem, isStep, type Placed } from '../../lib/reported'
  import { plural, time } from '../../lib/format'
  import Entry from '../Entry.svelte'
  import Icon from '../icons/Icon.svelte'
  import FixObject from '../FixObject.svelte'
  import PictureCheck from './PictureCheck.svelte'

  let {
    run,
    test = '',
    entries,
    steps,
    told = false,
    onlook,
  }: {
    run: string
    /** Empty: these are from outside of the tests. */
    test?: string
    entries: Placed[]
    steps: boolean
    /** What went wrong is told elsewhere, with its pictures and what helps: here it is only in its place. */
    told?: boolean
    /** Look at this entry in the timeline. */
    onlook?: (at: number) => void
  } = $props()

  const cases = $derived(casesOf(entries))
  /** Those that are not as they come. */
  let turned = $state.raw<ReadonlySet<number>>(new Set())
  const isOpen = (one: Case, index: number) => one.name === '' || one.problems > 0 !== turned.has(index)

  function toggle(index: number) {
    const next = new Set(turned)
    if (!next.delete(index)) next.add(index)
    turned = next
  }
</script>

{#each cases as one, index (index)}
  {@const open = isOpen(one, index)}
  {#if one.name}
    <button class="case" type="button" aria-expanded={open} onclick={() => toggle(index)}>
      <Icon name={open ? 'chevron-down' : 'chevron-right'} size={12} />
      <span class="name ellipsis">{one.name}</span>
      {#if one.problems > 0}<span class="bad">{plural(one.problems, 'problem')}</span>{:else}<span class="good"><Icon name="check" size={12} title="Nothing failed" /></span>{/if}
    </button>
  {/if}
  {#if open}
    <div class:inside={one.name}>
      {#each one.entries.filter(({ entry }) => steps || !isStep(entry)) as placed (placed.at)}
        {@const { entry } = placed}
        {@const check = isPictureCheck(entry)}
        {@const step = entry.kind === 'step'}
        {@const brief = told && isProblem(entry)}
        <Entry
          kind={entry.kind === 'output' ? entry.detail : entry.kind}
          text={entry.text.trimEnd()}
          detail={entry.kind === 'output' || brief ? '' : entry.detail}
          file={entry.file}
          line={entry.line}
          when={time(entry.t)}
          image={entry.image && !check && !step && !brief ? resultImageUrl(run, entry.image) : null}
          onshow={step && entry.image && onlook ? () => onlook(placed.at) : undefined}
        >
          {#if check && !brief}<PictureCheck check={checkOf(run, test, placed)} title={entry.text} />{/if}
          {#if entry.missing && test && !brief}<FixObject query={entry.missing} {test} />{/if}
        </Entry>
      {/each}
    </div>
  {/if}
{/each}

<style>
  .case {
    display: flex;
    align-items: center;
    gap: 6px;
    width: 100%;
    margin-top: 2px;
    padding: 2px var(--space-3);
    border: 0;
    background: none;
    color: var(--text);
    font-size: var(--text-s);
    font-weight: 650;
    text-align: left;
    cursor: pointer;
  }
  .case:hover {
    background: var(--hover-bg);
  }
  .case:focus-visible {
    outline-offset: -2px;
  }
  .name {
    min-width: 0;
  }
  .good {
    color: var(--tone-done-fg);
  }
  .bad {
    color: var(--tone-bad-fg);
    font-weight: 400;
  }
  .inside {
    margin-left: 17px;
    border-left: 1px solid var(--border);
  }
</style>
