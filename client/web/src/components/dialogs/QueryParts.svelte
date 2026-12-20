<script lang="ts">
  // The conditions of a query: each can be switched on and off, and changed.
  import { exactly, isPattern, type Part, plain, wordFor } from '../../lib/query'
  import type { Json } from '../../lib/types'

  let { parts = $bindable() }: { parts: Part[] } = $props()

  const id = $props.id()

  const change = (at: number, what: Partial<Part>) => (parts = parts.map((part, n) => (n === at ? { ...part, ...what } : part)))
  /** A pattern that only one text matches is shown as that text. */
  const textOf = (value: Json) => (typeof value === 'string' ? (plain(value) ?? value) : String(value))
  const isExact = (value: Json) => typeof value === 'string' && plain(value) !== null
  function typed(part: Part, at: number, input: HTMLInputElement) {
    if (isPattern(part)) change(at, { value: isExact(part.value) ? exactly(input.value) : input.value, on: true })
    else if (typeof part.value === 'number') {
      if (Number.isFinite(input.valueAsNumber)) change(at, { value: input.valueAsNumber, on: true })
    } else change(at, { value: input.value, on: true })
  }
</script>

<ul aria-label="Known by">
  {#each parts as part, at (`${part.property}:${part.name}`)}
    <li class:off={!part.on}>
      <input id="{id}-{at}" type="checkbox" checked={part.on} onchange={(event) => change(at, { on: event.currentTarget.checked })} />
      <label for="{id}-{at}" class="ellipsis" title={part.name}>{wordFor(part.name)}</label>
      {#if typeof part.value === 'boolean'}
        <select class="input compact" aria-label="{wordFor(part.name)} is" value={String(part.value)} onchange={(event) => change(at, { value: event.currentTarget.value === 'true', on: true })}>
          <option value="true">yes</option>
          <option value="false">no</option>
        </select>
      {:else if typeof part.value === 'string' || typeof part.value === 'number'}
        <span class="value">
          {#if isPattern(part)}
            <select class="input compact how" aria-label="{wordFor(part.name)}: how it is compared" value={isExact(part.value) ? 'is' : 'matches'} onchange={(event) => change(at, { value: event.currentTarget.value === 'is' ? exactly(textOf(part.value)) : textOf(part.value) })}>
              <option value="is">is</option>
              <option value="matches">matches</option>
            </select>
          {/if}
          <input class="input compact mono" type={typeof part.value === 'number' ? 'number' : 'text'} spellcheck="false" aria-label="{wordFor(part.name)} is" title={String(part.value)} value={isPattern(part) ? textOf(part.value) : String(part.value)} oninput={(event) => typed(part, at, event.currentTarget)} />
        </span>
      {:else}
        <code class="ellipsis" title={JSON.stringify(part.value)}>{JSON.stringify(part.value)}</code>
      {/if}
    </li>
  {/each}
</ul>

<style>
  ul {
    display: grid;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: var(--text-s);
  }
  li {
    display: grid;
    grid-template-columns: auto 8.5rem minmax(0, 1fr);
    align-items: center;
    gap: var(--space-2);
    min-height: 28px;
  }
  li.off {
    color: var(--text-muted);
  }
  .value {
    display: flex;
    gap: 4px;
    min-width: 0;
  }
  .value .input {
    min-width: 0;
  }
  .how {
    flex: none;
    width: auto;
  }
</style>
