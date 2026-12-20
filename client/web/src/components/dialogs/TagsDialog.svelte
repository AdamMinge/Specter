<script lang="ts">
  // Which tests to run, by their tags.
  import { runTests } from '../../lib/actions'
  import { plural } from '../../lib/format'
  import { live } from '../../lib/live.svelte'
  import { testsByTag, withTags } from '../../lib/tags'
  import { ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'

  let chosen = $state<Record<string, '' | 'with' | 'without'>>({})

  const infos = $derived(live.suite?.infos ?? {})
  const all = $derived(testsByTag(infos))
  const tags = $derived(all.flatMap(([tag]) => (chosen[tag] === 'with' ? [tag] : chosen[tag] === 'without' ? [`~${tag}`] : [])))
  const tests = $derived(withTags(infos, tags))

  function submit() {
    ui.dialog = null
    void runTests(null, { tags })
  }
</script>

<Dialog title="Run tests by their tags" submit="Run {plural(tests.length, 'test')}" disabled={tags.length === 0 || tests.length === 0 || live.busy} onsubmit={submit} onclose={() => (ui.dialog = null)}>
  <div class="tags">
    {#each all as [tag, having] (tag)}
      <label for="tag-{tag}" class="ellipsis" title={tag}>{tag}</label>
      <span class="muted">{plural(having.length, 'test')}</span>
      <select id="tag-{tag}" class="select compact" bind:value={() => chosen[tag] ?? '', (value) => (chosen[tag] = value)}>
        <option value="">does not matter</option>
        <option value="with">run those with it</option>
        <option value="without">leave those with it out</option>
      </select>
    {/each}
  </div>
  <p class="which" role="status">
    {#if tags.length === 0}<span class="muted">Choose what to do with a tag.</span>
    {:else if tests.length === 0}No test is left.
    {:else}Runs <span class="mono">{tests.join(', ')}</span>{/if}
  </p>
</Dialog>

<style>
  .tags {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto 13rem;
    gap: var(--space-2) var(--space-3);
    align-items: center;
  }
  .muted {
    font-size: var(--text-s);
  }
  .which {
    max-height: 6rem;
    overflow: auto;
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }
</style>
