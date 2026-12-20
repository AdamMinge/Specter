<script lang="ts">
  import { tick } from 'svelte'
  import { editable, parse, show } from '../lib/format'
  import type { Json, Property } from '../lib/types'
  import { messageOf } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'

  let {
    property,
    object,
    onset,
    oncheck,
    onchoose,
  }: {
    property: Property
    /** The id of the object it is a property of. */
    object: string
    onset: (object: string, value: Json) => Promise<boolean>
    /** Check that it has this value. */
    oncheck: () => void
    /** Choose how it is compared, and with what. */
    onchoose?: () => void
  } = $props()

  let editing = $state(false)
  let edited = '' // the object whose value is being edited: another one may be selected before that is done
  let button = $state<HTMLButtonElement>()
  let text = $state('')
  let problem = $state('')

  const plain = $derived(show(property.value))

  // The row stays when another object is selected; what was half typed was meant for the one before.
  $effect.pre(() => {
    if (object !== edited) editing = false
  })

  function begin() {
    if (property.read_only) return
    text = editable(property.value)
    problem = ''
    edited = object
    editing = true
  }
  async function commit() {
    if (!editing) return
    if (text === editable(property.value)) {
      editing = false
      return
    }
    let value: Json
    try {
      value = parse(text, property.value)
    } catch (error) {
      problem = messageOf(error)
      return
    }
    if (await onset(edited, value)) editing = false
  }
  async function onkeydown(event: KeyboardEvent) {
    if (event.key === 'Enter') await commit()
    else if (event.key === 'Escape') {
      event.stopPropagation()
      editing = false
    } else return
    if (editing) return // it was not taken
    await tick()
    button?.focus() // where one was, to go on with the keys
  }
  /** F7 checks the property one is at, where elsewhere it checks that the object exists. */
  function rowKey(event: KeyboardEvent) {
    if (event.key !== 'F7') return
    event.preventDefault()
    event.stopPropagation()
    oncheck()
  }
  const focus = (input: HTMLInputElement) => input.select()
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions (its controls have the focus) -->
<tr class:read-only={property.read_only} onkeydown={rowKey}>
  <th scope="row" class="ellipsis" title={property.name}>{property.name}</th>
  <td>
    {#if typeof property.value === 'boolean'}
      <label class="bool">
        <input
          type="checkbox"
          aria-label={property.name}
          checked={property.value}
          disabled={property.read_only}
          onchange={async (event) => {
            const box = event.currentTarget
            if (!(await onset(object, box.checked))) box.checked = property.value as boolean
          }}
        />
        {plain}
      </label>
    {:else if editing}
      <!-- svelte-ignore a11y_autofocus (it replaces what was just clicked) -->
      <input
        class="input compact mono"
        type="text"
        spellcheck="false"
        autofocus
        aria-label={property.name}
        aria-invalid={problem ? 'true' : undefined}
        title={problem || undefined}
        bind:value={text}
        use:focus
        {onkeydown}
        onblur={commit}
      />
      {#if problem}<small class="problem" role="alert">{problem}</small>{/if}
    {:else if property.read_only}
      <span class="value mono ellipsis" title={plain}>{plain}</span>
    {:else}
      <button class="value mono ellipsis" type="button" title={plain || 'empty'} aria-label="{property.name}: {plain || 'empty'}. Change it" bind:this={button} onclick={begin}>
        {#if plain}{plain}{:else}<span class="empty">empty</span>{/if}
      </button>
    {/if}
  </td>
  <td class="tools">
    <button class="icon-btn check" type="button" aria-label="Check {property.name}" title="Put a check into the recording that {property.name} has this value (F7)" onclick={oncheck}>
      <span class="word">Check</span><Icon name="checks" size={14} />
    </button>
    {#if onchoose}
      <button class="icon-btn narrow" type="button" aria-label="Compare {property.name} in another way…" title="Choose how {property.name} is compared, and with what…" onclick={onchoose}>
        <Icon name="chevron-down" size={12} />
      </button>
    {/if}
  </td>
</tr>

<style>
  tr {
    height: 28px;
    border-bottom: 1px solid var(--border);
    font-size: var(--text-s);
  }
  tr:hover {
    background: var(--hover-bg);
  }
  th {
    padding: 0 var(--space-2) 0 var(--space-3);
    font-weight: 400;
    text-align: left;
  }
  td {
    padding: 0;
  }
  .value {
    display: block;
    width: 100%;
    padding: 3px 6px;
    border: 1px solid transparent;
    border-radius: var(--radius-s);
    background: none;
    color: var(--text);
    text-align: left;
  }
  button.value {
    cursor: text;
  }
  button.value:hover {
    border-color: var(--input-border);
    background: var(--input-bg);
  }
  .read-only .value,
  .read-only th {
    color: var(--text-muted);
  }
  .empty {
    color: var(--text-muted);
    font-style: italic;
  }
  .bool {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 6px;
  }
  .problem {
    color: var(--tone-bad-fg);
  }
  .tools {
    text-align: right;
    white-space: nowrap;
  }
  .narrow {
    width: 18px;
    margin-left: -4px;
  }
  /* The word is there for the row one is at; the value makes room for it. */
  .tools {
    position: relative;
  }
  .word {
    display: none;
    font-size: var(--text-xs);
  }
  tr:hover .check,
  .check:focus-visible {
    position: absolute;
    top: 2px;
    right: 18px;
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    width: auto;
    padding: 0 6px;
    background: var(--surface-3);
    color: var(--text);
  }
  tr:hover .word,
  .check:focus-visible .word {
    display: inline;
  }
  tr:hover td:not(.tools),
  tr:has(.check:focus-visible) td:not(.tools) {
    padding-right: var(--space-7);
  }
</style>
