<script lang="ts">
  // The selected object as it looks now, or its window with the object marked. A click selects what is there.
  import { pick } from '../lib/actions'
  import * as api from '../lib/api'
  import { live } from '../lib/live.svelte'
  import { selection } from '../lib/selection.svelte'
  import { attempt } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import EmptyState from './ui/EmptyState.svelte'

  let fit = $state(true)
  const pointed = $derived.by(() => {
    void live.treeVersion // the tree itself is not watched
    const node = selection.pointed === null ? undefined : live.tree.nodes.get(selection.pointed)
    return node && (node.name ? `${node.name} (${node.type})` : node.type)
  })
  const preview = $derived(live.preview && live.preview.object === selection.id ? live.preview : null)

  // While the next picture is on its way the old one stays, so that nothing flickers.
  let shown = $state.raw<{ url: string; width: number; height: number } | null>(null)
  let last = 0
  $effect(() => {
    if (!preview || preview.empty) {
      if (!preview && selection.id !== null) return
      shown = null
      return
    }
    const { seq, target, width, height } = preview
    const next = { url: api.previewUrl(seq), width, height }
    const image = new Image()
    // Every picture that is there in time is shown, also when a newer one is on its way: something that moves all the
    // time would else never be seen.
    image.onload = () => {
      if (seq < last || preview?.target !== target || preview.empty) return
      last = seq
      shown = next
    }
    image.src = next.url
  })

  async function onclick(event: MouseEvent) {
    const box = (event.currentTarget as HTMLElement).getBoundingClientRect()
    if (!shown || box.width === 0) return
    const x = ((event.clientX - box.left) / box.width) * shown.width
    const y = ((event.clientY - box.top) / box.height) * shown.height
    const found = await attempt(() => api.pickAt(x, y))
    if (found && found.id !== selection.id) await selection.select(found.id)
  }
  const percent = (part: number, whole: number) => `${(100 * part) / whole}%`
</script>

<section class="panel" id="preview" aria-label="Preview">
  <div class="panel-bar">
    <h2 class="eyebrow">Preview</h2>
    <span class="grow"></span>
    <div class="switch" role="radiogroup" aria-label="What the picture shows">
      {#each [['window', 'Window'], ['object', 'Object']] as const as [scope, label] (scope)}
        <button type="button" role="radio" aria-checked={selection.scope === scope} onclick={() => selection.setScope(scope)}>{label}</button>
      {/each}
    </div>
    <button class="icon-btn" type="button" aria-pressed={fit} aria-label="Fit the picture into the panel" title="Fit the picture into the panel" onclick={() => (fit = !fit)}>
      <Icon name="expand" />
    </button>
  </div>
  {#if live.marking}
    <div class="picking">
      <Icon name="target" size={14} />
      <p>Point at an object in the application and hold still.{#if pointed}{' '}<strong class="mono">{pointed}</strong>{/if}</p>
      <button class="btn small" type="button" aria-label="Stop picking" title="Stop picking, and take what was pointed at last (Escape)" onclick={pick}>Stop</button>
    </div>
  {/if}
  <div class="panel-body stage" class:fit>
    {#if selection.id === null}
      <EmptyState icon="target" title="Nothing is selected">
        {#if live.connected}
          <p>Choose an object in the tree, or <button class="link" type="button" onclick={pick}>pick one</button> by pointing at it in the application.</p>
        {:else}
          <p>The selected object is shown here as it looks in the application.</p>
        {/if}
      </EmptyState>
    {:else if preview?.empty}
      <EmptyState icon="window" title="There is nothing to see">
        <p>The object is not visible, or it is not a widget.</p>
      </EmptyState>
    {:else if shown}
      <button class="picture" type="button" {onclick} aria-label="Picture of the {selection.scope}: click to select what is there" style:--w={shown.width} style:--h={shown.height}>
        <img src={shown.url} alt="" draggable="false" />
        {#if preview?.frame && selection.scope === 'window'}
          <span
            class="frame"
            style:left={percent(preview.frame.x, preview.width)}
            style:top={percent(preview.frame.y, preview.height)}
            style:width={percent(preview.frame.width, preview.width)}
            style:height={percent(preview.frame.height, preview.height)}
          ></span>
        {/if}
      </button>
    {/if}
  </div>
</section>

<style>
  .switch {
    display: flex;
    padding: 2px;
    border: 1px solid var(--border);
    border-radius: var(--radius-s);
    background: var(--surface-inset);
  }
  .switch button {
    padding: 1px 10px;
    border: 0;
    border-radius: 4px;
    background: none;
    color: var(--text-muted);
    font-size: var(--text-s);
    cursor: pointer;
  }
  .switch button[aria-checked='true'] {
    background: var(--surface-3);
    color: var(--text);
  }
  .picking {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1) var(--space-3);
    border-bottom: 1px solid var(--accent-border);
    background: var(--accent-soft);
    font-size: var(--text-s);
  }
  .picking p {
    flex: 1;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .picking > :global(svg) {
    flex: none;
  }
  .stage {
    display: grid;
    container-type: size;
    place-items: safe center;
    padding: var(--space-3);
    background: var(--surface-inset);
  }
  .picture {
    position: relative;
    display: block;
    padding: 0;
    border: 0;
    background: none;
    box-shadow: var(--shadow-1);
    cursor: crosshair;
    line-height: 0;
  }
  .picture img {
    display: block;
    width: calc(var(--w) * 1px);
    height: auto;
  }
  /* Never larger than it is, and as small as both sides of the panel need. */
  .fit .picture img {
    width: min(calc(var(--w) * 1px), 100cqw - 24px, (100cqh - 24px) * var(--w) / var(--h));
  }
  .frame {
    position: absolute;
    border-radius: 2px;
    box-shadow:
      0 0 0 2px var(--accent),
      0 0 0 5px var(--accent-ring);
    pointer-events: none;
  }
</style>
