<script lang="ts">
  // Checks of the selected object's properties: which, how they are compared, and with what. Proposed is what is now.
  import { insert } from '../../lib/actions'
  import { comparisons, expected, proposal } from '../../lib/checks'
  import { plural, show } from '../../lib/format'
  import { selection } from '../../lib/selection.svelte'
  import type { Addition, Comparison, Json } from '../../lib/types'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'

  interface Choice {
    name: string
    value: Json
    on: boolean
    how: Comparison
    text: string
    problem: string
  }

  // The values as they are now: they must not change under what one types.
  const object = selection.detail
  const first = ui.property
  let choices = $state<Choice[]>(
    (object?.properties ?? [])
      .toSorted((a, b) => Number(b.name === first) - Number(a.name === first))
      .map(({ name, value }) => ({ name, value, on: name === first, how: 'equals', text: proposal(value, 'equals'), problem: '' })),
  )
  let filter = $state('')
  let busy = $state(false)
  let problem = $state('')

  const on = $derived(choices.filter((choice) => choice.on))
  const shown = $derived(choices.filter((c) => c.on || c.name.toLowerCase().includes(filter.trim().toLowerCase())))
  const close = () => (ui.dialog = null)

  $effect(() => {
    if (!object) close()
  })

  function compare(choice: Choice, how: Comparison) {
    // What nobody has changed is proposed anew: a pattern is written in another way than a text.
    if (choice.text === proposal(choice.value, choice.how)) choice.text = proposal(choice.value, how)
    choice.how = how
    choice.problem = ''
  }
  async function add() {
    if (!object) return
    const additions: Addition[] = []
    for (const choice of on) {
      choice.problem = ''
      try {
        const { name, how, text, value } = choice
        additions.push({ action: 'checkProperty', args: { name, expected: expected(text, value, how), ...(how === 'equals' ? {} : { how }) } })
      } catch (error) {
        choice.problem = messageOf(error)
      }
    }
    if (on.some((choice) => choice.problem)) return
    busy = true
    problem = ''
    try {
      await insert(additions, object.id)
      close()
      ui.say(on.length === 1 ? `The recording checks ${on[0].name}.` : `The recording checks ${plural(on.length, 'property', 'properties')}.`, 'done')
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
</script>

{#if object}
  <Dialog title="Check {object.name || object.type}" submit={on.length > 1 ? `Add ${on.length} checks` : 'Add the check'} {busy} disabled={on.length === 0} {problem} wide onsubmit={add} onclose={close}>
    <input class="input" type="search" placeholder="Find a property" aria-label="Find a property" data-autofocus={first === null ? '' : undefined} bind:value={filter} onkeydown={(e) => e.key === 'Enter' && e.preventDefault()} />
    <ul>
      {#each shown as choice (choice.name)}
        <li class:on={choice.on}>
          <label class="name"><input type="checkbox" bind:checked={choice.on} /> <span class="ellipsis" title={choice.name}>{choice.name}</span></label>
          {#if choice.on}
            <select class="select compact" aria-label="{choice.name}: how it is compared" value={choice.how} onchange={(e) => compare(choice, e.currentTarget.value as Comparison)}>
              {#each comparisons(choice.value) as [how, words] (how)}<option value={how}>{words}</option>{/each}
            </select>
            <span class="value">
              {#if typeof choice.value === 'boolean'}
                <select class="select compact" aria-label="{choice.name}: expected" bind:value={choice.text}><option>true</option><option>false</option></select>
              {:else if choice.text.includes('\n')}
                <textarea class="textarea" rows="3" spellcheck="false" aria-label="{choice.name}: expected" data-autofocus={choice.name === first ? '' : undefined} bind:value={choice.text}></textarea>
              {:else}
                <input class="input compact mono" type="text" spellcheck="false" autocomplete="off" aria-label="{choice.name}: expected" aria-invalid={choice.problem ? 'true' : undefined} placeholder="empty" data-autofocus={choice.name === first ? '' : undefined} bind:value={choice.text} />
              {/if}
              {#if choice.problem}<small class="problem" role="alert">{choice.problem}</small>{/if}
            </span>
          {:else}
            <span class="now mono muted ellipsis" title={show(choice.value)}>{show(choice.value) || 'empty'}</span>
          {/if}
        </li>
      {:else}
        <li class="none muted">No property matches “{filter}”.</li>
      {/each}
    </ul>
  </Dialog>
{/if}

<style>
  ul {
    height: min(22rem, 50vh);
    margin: 0;
    padding: 0;
    border: 1px solid var(--border);
    border-radius: var(--radius-s);
    overflow: auto;
    list-style: none;
  }
  li {
    display: grid;
    grid-template-columns: minmax(8rem, 13rem) 10.5rem minmax(0, 1fr);
    align-items: center;
    gap: var(--space-2);
    min-height: 32px;
    padding: 2px var(--space-2);
    font-size: var(--text-s);
  }
  li + li {
    border-top: 1px solid var(--border);
  }
  li.on {
    background: var(--selected-bg);
  }
  .name {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    min-width: 0;
    font-weight: 500;
  }
  .now {
    grid-column: 2 / -1;
  }
  .value {
    min-width: 0;
  }
  .value .textarea {
    display: block;
    font-size: var(--text-s);
  }
  .problem {
    color: var(--tone-bad-fg);
  }
  .none {
    display: block;
    padding: var(--space-3);
  }
</style>
