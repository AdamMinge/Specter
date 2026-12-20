<script lang="ts">
  // What a query finds, in the picture of its window and by name; one of them can be chosen.
  import { foundUrl } from '../../lib/api'
  import { live } from '../../lib/live.svelte'
  import type { Shown } from '../../lib/types'

  let { shown, onchoose }: { shown: Shown; onchoose: (id: string) => void } = $props()

  const NAMED = 12
  const nameOf = (id: string) => {
    const node = live.tree.nodes.get(id)
    return node ? `${node.name || node.label || 'without a name'} (${node.type})` : 'An object'
  }
  const percent = (part: number, whole: number) => `${(100 * part) / whole}%`
</script>

{#if shown.picture}
  {@const { seq, width, height } = shown.picture}
  <div class="picture" style:aspect-ratio="{width} / {height}" style:max-width="{width}px">
    <img src={foundUrl(seq)} alt="The window with what the query finds" draggable="false" />
    {#each Object.entries(shown.frames) as [id, frame] (id)}
      <button
        type="button"
        title="{nameOf(id)}: use this one"
        aria-label="Use {nameOf(id)}"
        style:left={percent(frame.x, width)}
        style:top={percent(frame.y, height)}
        style:width={percent(frame.width, width)}
        style:height={percent(frame.height, height)}
        onclick={() => onchoose(id)}
      ></button>
    {/each}
  </div>
{/if}
{#if shown.count > 1}
  <ul aria-label="Found">
    {#each shown.ids.slice(0, NAMED) as id (id)}
      <li><button class="link ellipsis" type="button" onclick={() => onchoose(id)}>{nameOf(id)}</button></li>
    {/each}
    {#if shown.count > NAMED}<li class="muted">and {shown.count - NAMED} more</li>{/if}
  </ul>
{:else if !shown.picture}
  <p class="muted">{nameOf(shown.ids[0])}. It cannot be seen now.</p>
{/if}

<style>
  .picture {
    position: relative;
    width: 100%;
    border: 1px solid var(--border);
    line-height: 0;
  }
  img {
    width: 100%;
    height: 100%;
  }
  .picture button {
    position: absolute;
    box-sizing: border-box;
    padding: 0;
    border: 2px solid var(--accent);
    border-radius: 2px;
    background: color-mix(in srgb, var(--accent) 14%, transparent);
    cursor: pointer;
  }
  .picture button:hover {
    background: color-mix(in srgb, var(--accent) 34%, transparent);
  }
  ul {
    max-height: 9rem;
    margin: 0;
    padding: 0;
    overflow: auto;
    list-style: none;
    font-size: var(--text-s);
  }
  .link {
    max-width: 100%;
    text-align: left;
  }
</style>
