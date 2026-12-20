<script lang="ts">
  // The field for the name of a test: it takes what one types, and says at once what a name cannot have.
  import type { Snippet } from 'svelte'
  import { testName, wrongInName } from '../../lib/testName'

  let {
    name = $bindable(),
    placeholder = '',
    children,
  }: {
    name: string
    placeholder?: string
    /** What becomes of the name. */
    children: Snippet<[string]>
  } = $props()

  const id = $props.id()
  const wrong = $derived(wrongInName(name))
  const all = (field: HTMLInputElement) => void queueMicrotask(() => field.select())
</script>

<label class="field">
  <span>Name</span>
  <input class="input" type="text" spellcheck="false" autocomplete="off" {placeholder} aria-invalid={wrong ? 'true' : undefined} aria-describedby={id} bind:value={name} data-autofocus use:all />
  <small {id} class:wrong>
    {#if wrong}{wrong}{:else if testName(name) === 'test_'}Letters, digits and underscores.{:else}{@render children(testName(name))}{/if}
  </small>
</label>

<style>
  .wrong {
    color: var(--tone-bad-fg);
  }
</style>
