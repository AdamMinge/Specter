<script lang="ts">
  // One argument of a step, in the field that fits it (see `lib/arguments.ts`).
  import type { Entered, Field, Place } from '../../lib/arguments'
  import TableField from './TableField.svelte'

  let { field, value, onchange, problem = '', columns = [], first = false }: {
    field: Field
    value: Entered
    onchange: (value: Entered) => void
    /** Why it does not fit. */
    problem?: string
    /** Of a table. */
    columns?: string[]
    /** It gets the focus when the dialog opens. */
    first?: boolean
  } = $props()

  const id = $props.id()
  const about = $derived(problem || field.hint ? `${id}-about` : undefined)
  const invalid = $derived(problem ? 'true' as const : undefined)
  const focus = $derived(first ? '' : undefined)

  const MODIFIERS = [['ctrl', 'Ctrl'], ['shift', 'Shift'], ['alt', 'Alt'], ['meta', 'Meta']] as const
  const held = $derived(typeof value === 'string' ? value.split('+') : [])
  const hold = (name: string, down: boolean) =>
    onchange(MODIFIERS.map(([key]) => key as string).filter((key) => (key === name ? down : held.includes(key))).join('+'))
  const place = $derived(value as Place)
</script>

{#snippet note()}
  {#if problem}<small class="problem" id={about} role="alert">{problem}</small>
  {:else if field.hint}<small id={about}>{field.hint}</small>{/if}
{/snippet}

{#if field.kind === 'switch'}
  <label class="check"><input type="checkbox" checked={value === true} data-autofocus={focus} onchange={(e) => onchange(e.currentTarget.checked)} /> {field.label}</label>
{:else if field.kind === 'modifiers'}
  <fieldset>
    <legend>{field.label}</legend>
    <div class="keys">
      {#each MODIFIERS as [name, label] (name)}
        <label class="check"><input type="checkbox" checked={held.includes(name)} onchange={(e) => hold(name, e.currentTarget.checked)} /> {label}</label>
      {/each}
    </div>
  </fieldset>
{:else if field.kind === 'place'}
  <div class="field" role="group" aria-labelledby="{id}-label">
    <span id="{id}-label">{field.label}</span>
    <div class="place">
      <select class="select" aria-label="{field.label}: how it is told" value={place.by} onchange={(e) => onchange({ ...place, by: e.currentTarget.value as Place['by'] })}>
        <option value="text">called</option>
        <option value="number">number</option>
      </select>
      <input class="input" type="text" spellcheck="false" autocomplete="off" aria-label={field.label} aria-invalid={invalid} aria-describedby={about} value={place.text} data-autofocus={focus} oninput={(e) => onchange({ ...place, text: e.currentTarget.value })} />
    </div>
    {@render note()}
  </div>
{:else if field.kind === 'table'}
  <div class="field wide">
    <span>{field.label}</span>
    <TableField label={field.label} {columns} bind:rows={() => value as string[][], onchange} />
  </div>
{:else if field.kind === 'fixed'}
  <div class="field">
    <span>{field.label}</span>
    <code class="fixed ellipsis" title={value as string}>{value}</code>
  </div>
{:else}
  <label class="field" class:wide={field.kind === 'lines'}>
    <span>{field.label}</span>
    {#if field.kind === 'choice'}
      <select class="select" value={value as string} data-autofocus={focus} onchange={(e) => onchange(e.currentTarget.value)}>
        {#each field.choices ?? [] as [choice, label] (choice)}<option value={choice}>{label}</option>{/each}
      </select>
    {:else if field.kind === 'lines'}
      <textarea class="textarea" spellcheck="false" rows={Math.min(8, Math.max(2, (value as string).split('\n').length))} aria-invalid={invalid} aria-describedby={about} value={value as string} data-autofocus={focus} oninput={(e) => onchange(e.currentTarget.value)}></textarea>
    {:else}
      <input
        class="input"
        type="text"
        inputmode={field.kind === 'number' || field.kind === 'whole' || field.kind === 'percent' ? 'decimal' : undefined}
        spellcheck="false"
        autocomplete="off"
        aria-invalid={invalid}
        aria-describedby={about}
        value={value as string}
        data-autofocus={focus}
        oninput={(e) => onchange(e.currentTarget.value)}
      />
    {/if}
    {@render note()}
  </label>
{/if}

<style>
  .field {
    align-content: start;
  }
  .field.wide,
  fieldset {
    grid-column: 1 / -1;
  }
  fieldset {
    margin: 0;
    padding: 0;
    border: 0;
  }
  legend {
    padding: 0;
    font-weight: 600;
  }
  .keys {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-4);
    padding-top: var(--space-1);
  }
  .check {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }
  .place {
    display: flex;
    gap: var(--space-1);
  }
  .place .select {
    flex: none;
    width: auto;
  }
  .place .input {
    min-width: 0;
  }
  .textarea {
    min-height: 4rem;
    resize: vertical;
  }
  .fixed {
    justify-self: start;
    max-width: 100%;
  }
  .field .problem {
    color: var(--tone-bad-fg);
  }
</style>
