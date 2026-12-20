<script lang="ts">
  import { editable, parse } from '../lib/format'
  import type { Json, Method } from '../lib/types'
  import { messageOf } from '../lib/ui.svelte'

  let { method, oncall }: { method: Method; oncall: (args: Json[]) => void } = $props()

  // svelte-ignore state_referenced_locally
  let values = $state(method.parameters.map((p) => (typeof p.default === 'boolean' ? p.default : editable(p.default))))
  let problem = $state('')

  function call() {
    problem = ''
    const args: Json[] = []
    for (const [i, parameter] of method.parameters.entries()) {
      const value = values[i]
      try {
        args.push(typeof value === 'boolean' ? value : parse(value, parameter.default))
      } catch (error) {
        problem = `${parameter.name}: ${messageOf(error)}`
        return
      }
    }
    oncall(args)
  }
</script>

<form
  class="method"
  onsubmit={(event) => {
    event.preventDefault()
    call()
  }}
>
  <span class="name mono">{method.name}</span>
  {#each method.parameters as parameter, i (i)}
    {#if typeof parameter.default === 'boolean'}
      <label class="parameter"><input type="checkbox" bind:checked={values[i] as boolean} /> {parameter.name || `argument ${i + 1}`}</label>
    {:else}
      <label class="parameter">
        <span>{parameter.name || `argument ${i + 1}`}</span>
        <input class="input compact mono" type="text" spellcheck="false" bind:value={values[i]} />
      </label>
    {/if}
  {/each}
  <button class="btn small" type="submit" aria-label="Call {method.name}">Call</button>
  {#if problem}<small class="problem" role="alert">{problem}</small>{/if}
</form>

<style>
  .method {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-1) var(--space-2);
    padding: 5px var(--space-3);
    font-size: var(--text-s);
  }
  .method:hover {
    background: var(--hover-bg);
  }
  .method + :global(.method) {
    border-top: 1px solid var(--border);
  }
  .name {
    flex: 1 1 8rem;
    overflow-wrap: anywhere;
  }
  .parameter {
    display: flex;
    align-items: center;
    gap: 6px;
    color: var(--text-muted);
  }
  .parameter .input {
    width: 7rem;
  }
  .problem {
    flex-basis: 100%;
    color: var(--tone-bad-fg);
  }
</style>
