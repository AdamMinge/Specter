<script lang="ts">
  // At a failure for an object that was not found: mend its query, and then try the test again.
  import { fixObject, runTests } from '../lib/actions'
  import { live } from '../lib/live.svelte'
  import { repairs } from '../lib/repairs.svelte'

  let {
    query,
    test,
    again = (name) => void runTests([name]),
    offer = true,
  }: {
    query: string
    test: string
    /** Run the test as it ran when it failed. */
    again?: (test: string) => void
    /** Offer that afterwards as well; not where the button to run it stands beside this one. */
    offer?: boolean
  } = $props()

  const there = $derived(live.suite?.tests.includes(test) ?? false)

  function fix() {
    const [run, name] = [again, test] // by then something else may be shown here
    fixObject(query, there ? () => run(name) : undefined)
  }
</script>

<span class="fix" class:offer>
  <button class="btn small" type="button" title="Choose the object it should find, or correct its query" onclick={fix}>Fix this object…</button>
  {#if offer && repairs.has(query)}
    <span role="status">The object map has changed.</span>
    <button class="btn small primary" type="button" disabled={live.busy || !there} onclick={() => again(test)}>Run {test} again</button>
  {/if}
</span>

<style>
  .fix {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
  }
  .offer {
    margin: var(--space-1) 0 var(--space-2);
  }
</style>
