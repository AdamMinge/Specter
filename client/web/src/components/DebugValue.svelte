<script lang="ts">
  // A name and its value in one line. Open, it shows the whole value, and a text as it reads.
  import { type Snippet, untrack } from 'svelte'
  import { copyText } from '../lib/clipboard'
  import { debug } from '../lib/debug.svelte'
  import type { Evaluated } from '../lib/types'
  import { ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'

  let {
    name,
    value,
    load,
    tools,
  }: {
    name: string
    /** Null: there is none, at the moment. */
    value: Evaluated | null
    /** Asks for the whole value, when `value` is cut off. */
    load?: () => Promise<Evaluated | null>
    tools?: Snippet
  } = $props()

  let open = $state(false)
  let loaded = $state.raw<Evaluated | null>(null)
  $effect(() => {
    void debug.pause
    void debug.frame
    if (!open || !load) return
    let wanted = true
    void untrack(load).then((found) => {
      if (wanted && found?.ok) loaded = found // until then the last one stays: nothing flickers
    })
    return () => (wanted = false)
  })
  const whole = $derived((open && loaded) || value)
  const title = $derived(value ? `${name}\n${value.type ? `${value.type}: ` : ''}${value.text.slice(0, 500)}` : name)
  const text = $derived(whole ? (whole.plain ?? whole.text) : '')
</script>

<li>
  <div class="line">
    <button type="button" class="row mono" class:expression={!load && !!tools} class:alone={!value && !debug.standing} aria-expanded={open} title={title} onclick={() => (open = !open)}>
      <span class="name">{name}</span>
      <span class="value" class:wrong={value && !value.ok}>{value?.text ?? ''}</span>
    </button>
    {@render tools?.()}
  </div>
  {#if open && whole}
    <div class="whole">
      <pre>{text}</pre>
      <div class="foot">
        <span>{whole.type}{whole.plain !== null ? `, ${whole.plain.length} characters` : ''}</span>
        <button class="icon-btn" type="button" aria-label="Copy the value of {name}" title="Copy" onclick={() => copyText(text) && ui.say('The value is copied.', 'done')}><Icon name="copy" size={12} /></button>
      </div>
    </div>
  {/if}
</li>

<style>
  li {
    border-top: 1px solid var(--border);
  }
  .line {
    display: flex;
    align-items: center;
    padding-right: var(--space-2);
  }
  .line:hover {
    background: var(--hover-bg);
  }
  .row {
    display: grid;
    flex: 1;
    grid-template-columns: minmax(4rem, 38%) minmax(0, 1fr);
    gap: var(--space-2);
    min-width: 0;
    padding: 3px 0 3px var(--space-3);
    border: 0;
    background: none;
    color: var(--text);
    text-align: left;
    cursor: pointer;
  }
  /* Two expressions may differ only at their end; names of variables are short, and their values stand in a column. */
  .row.expression {
    grid-template-columns: fit-content(62%) minmax(0, 1fr);
  }
  .row.alone {
    grid-template-columns: 1fr 0;
  }
  .row:focus-visible {
    outline-offset: -2px;
  }
  .name,
  .value {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .name {
    color: var(--code-function);
  }
  .wrong {
    color: var(--text-muted);
    font-style: italic;
  }
  .whole {
    margin: 0 var(--space-2) var(--space-2) var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-s);
    background: var(--surface-inset);
  }
  pre {
    max-height: 14rem;
    margin: 0;
    padding: var(--space-2);
    overflow: auto;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }
  .foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-left: var(--space-2);
    border-top: 1px solid var(--border);
    color: var(--text-muted);
    font-size: var(--text-xs);
  }
</style>
