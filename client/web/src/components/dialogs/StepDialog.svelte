<script lang="ts">
  // Change the selected step: its arguments and its object, all as one change that can be undone.
  import { typeOf } from '../../lib/actions'
  import * as api from '../../lib/api'
  import { changedArgs, counts, type Entered, entered, type Field, fieldsOf, hasObject } from '../../lib/arguments'
  import { live } from '../../lib/live.svelte'
  import { textOfKey } from '../../lib/qt-keys'
  import { selection } from '../../lib/selection.svelte'
  import type { Json } from '../../lib/types'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import ArgumentField from '../ui/ArgumentField.svelte'
  import Dialog from '../ui/Dialog.svelte'

  // As it is now: what comes from elsewhere while one types must not change the fields.
  const at = live.events.findIndex((event) => event.seq === ui.step)
  const step = live.events[at]
  const fields: Field[] = step ? fieldsOf(step) : []
  const object = selection.detail

  let values = $state.raw<Record<string, Entered>>(Object.fromEntries(fields.map((f) => [f.name, entered(f, step.args[f.name])])))
  let problems = $state.raw<Record<string, string>>({})
  let other = $state(false) // the selected object instead of its own
  let busy = $state(false)
  let problem = $state('')

  const shown = $derived(fields.filter((f) => counts(f, values)))
  const was = step ? typeOf(step.query) : ''
  const columns = step && Array.isArray(step.args.columns) ? step.args.columns.map((c: Json) => (typeof c === 'string' ? c : `Column ${c}`)) : []
  const close = () => (ui.dialog = null)

  $effect(() => {
    if (!step) close()
  })

  function set(name: string, value: Entered) {
    const before = values
    values = { ...before, [name]: value }
    if (!step.action.startsWith('key') || (name !== 'key' && name !== 'modifiers')) return
    // The text goes with the key, unless somebody has written another one.
    const text = (from: Record<string, Entered>) => textOfKey(Number(from.key), String(from.modifiers))
    if (before.text === text(before) || before.text === '') values = { ...values, text: text(values) }
  }
  async function save() {
    const changed = changedArgs(step, fields, values)
    problems = changed.problems
    if (Object.keys(problems).length > 0) return
    const args = JSON.stringify(changed.args) === JSON.stringify(step.args) ? undefined : changed.args
    if (!args && !other) return close()
    busy = true
    problem = ''
    try {
      await api.changeRecorded(step.seq, { ...(args ? { args } : {}), ...(other && object ? { object: object.id } : {}) })
      close()
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
</script>

{#if step}
  <Dialog title="Change step {at + 1}" submit="Change" {busy} {problem} onsubmit={save} onclose={close}>
    <code class="line">{step.line}</code>
    {#if fields.length > 0}
      <div class="fields">
        {#each shown as field, i (field.name)}
          <ArgumentField {field} value={values[field.name]} problem={problems[field.name]} {columns} first={i === shown.findIndex((f) => f.kind !== 'fixed')} onchange={(value) => set(field.name, value)} />
        {/each}
      </div>
      {#if step.args.masked}<p class="hint muted">Passwords are not recorded. What you write here stands in the script for everybody to read.</p>{/if}
    {/if}
    {#if hasObject(step)}
      <fieldset>
        <legend>Object</legend>
        <label><input type="radio" name="object" checked={!other} onchange={() => (other = false)} /> <span class="ellipsis">{step.object || 'As it is'}{#if was}<small>{was}</small>{/if}</span></label>
        <label class:muted={!object}>
          <input type="radio" name="object" checked={other} disabled={!object} onchange={() => (other = true)} />
          <span class="ellipsis">{#if object}The selected object: {object.name || object.type}{#if object.name}<small>{object.type}</small>{/if}{:else}The selected object (select one in the tree first){/if}</span>
        </label>
        {#if other && object && was && was !== object.type}<p class="hint" role="status">The step is about a {was}. It may not work with a {object.type}.</p>{/if}
      </fieldset>
    {/if}
  </Dialog>
{/if}

<style>
  .line {
    overflow: hidden;
    max-height: 4.2em;
    padding: var(--space-1) var(--space-2);
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }
  .fields {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(12rem, 1fr));
    gap: var(--space-3) var(--space-4);
  }
  fieldset {
    display: grid;
    gap: var(--space-1);
    min-width: 0;
    margin: 0;
    padding: 0;
    border: 0;
  }
  legend {
    margin-bottom: var(--space-1);
    padding: 0;
    font-weight: 600;
  }
  label {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    min-width: 0;
  }
  label small {
    margin-left: var(--space-2);
    color: var(--text-muted);
    font-size: var(--text-s);
  }
  .hint {
    font-size: var(--text-s);
  }
  p.hint:not(.muted) {
    color: var(--tone-attention-fg);
  }
</style>
