<script lang="ts">
  // The pictures of a `checkPicture`: side by side, or the new one over the expected one with a line to move.
  import { resultImageUrl } from '../../lib/api'
  import type { PictureCheck } from '../../lib/ui.svelte'

  let { check }: { check: PictureCheck } = $props()

  type Size = { width: number; height: number }
  const GAP = 16
  const CAPTION = 22
  const EDGE = 2 // for the outline of the pictures
  const LARGEST = 4 // times: a button is small, and what differs in it is smaller

  const pictures = $derived(
    [{ key: 'expected', label: 'Expected', image: check.expected }, { key: 'actual', label: 'Now', image: check.actual }, { key: 'difference', label: 'What differs', image: check.difference }]
      .filter((one): one is { key: string; label: string; image: string } => one.image !== null)
      .map((one) => ({ ...one, url: resultImageUrl(check.run, one.image) })),
  )
  const both = $derived(check.expected !== null)
  let over = $state(false)
  let line = $state(50) // in percent: left of it is the expected picture
  let sizes = $state<Record<string, Size>>({})
  let room = $state<Size>({ width: 0, height: 0 })

  /** All in one scale, so that a difference in size can be seen as well. */
  const widest = $derived(Math.max(1, ...Object.values(sizes).map((size) => size.width)))
  const highest = $derived(Math.max(1, ...Object.values(sizes).map((size) => size.height)))
  const scale = $derived.by(() => {
    const columns = over ? 1 : pictures.length
    const fits = Math.min((room.width - EDGE - GAP * (columns - 1)) / columns / widest, (room.height - EDGE - CAPTION) / highest)
    return fits > 1 ? Math.min(LARGEST, Math.floor(fits)) : Math.max(0.05, fits)
  })
  const width = (key: string) => `${Math.floor((sizes[key]?.width ?? 0) * scale)}px` // not rounded up: together they would not fit

  function loaded(event: Event, key: string) {
    const image = event.currentTarget as HTMLImageElement
    sizes[key] = { width: image.naturalWidth, height: image.naturalHeight }
  }
</script>

{#snippet picture(one: (typeof pictures)[number])}
  <img src={one.url} alt="{one.label}: {check.name}" style:width={width(one.key)} class:pixels={scale > 1} onload={(event) => loaded(event, one.key)} />
{/snippet}

<div class="compare">
  {#if both}
    <div class="how" role="group" aria-label="How to compare">
      <button class="btn small" type="button" aria-pressed={!over} onclick={() => (over = false)}>Side by side</button>
      <button class="btn small" type="button" aria-pressed={over} onclick={() => (over = true)}>One over the other</button>
      {#if over}
        <label class="line"><span>Expected</span><input type="range" min="0" max="100" bind:value={line} aria-label="Line between the expected picture, at the left, and the one of now" /><span>Now</span></label>
      {/if}
    </div>
  {/if}
  <div class="room" bind:clientWidth={room.width} bind:clientHeight={room.height}>
    {#if over}
      <div class="stage">
        {#each pictures.slice(0, 2) as one, i (one.key)}
          <div class="layer" style:clip-path={i === 1 ? `inset(0 0 0 ${line}%)` : `inset(0 ${100 - line}% 0 0)`} style:width="{widest * scale}px" style:height="{highest * scale}px">{@render picture(one)}</div>
        {/each}
        <span class="edge" style:left="{line}%"></span>
        <!-- The same line for the pointer: anywhere in the picture. -->
        <input class="over" type="range" min="0" max="100" step="0.5" bind:value={line} tabindex="-1" aria-hidden="true" />
      </div>
    {:else}
      {#each pictures as one (one.key)}
        <figure>
          <figcaption>{one.label}{#if sizes[one.key]} <span class="size">{sizes[one.key].width} × {sizes[one.key].height}</span>{/if}</figcaption>
          {@render picture(one)}
        </figure>
      {/each}
    {/if}
  </div>
</div>

<style>
  .compare {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: var(--space-3);
    width: 100%;
    min-width: 0;
    min-height: 0;
  }
  .how {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-2);
  }
  .btn[aria-pressed='true'] {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .line {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    margin-left: var(--space-3);
    color: var(--text-muted);
    font-size: var(--text-s);
  }
  .line input {
    width: 14rem;
    accent-color: var(--accent);
  }
  .room {
    display: flex;
    flex: 1;
    justify-content: center;
    gap: 16px;
    min-height: 0;
    padding: 1px;
    overflow: hidden;
  }
  figure {
    margin: 0;
  }
  figcaption {
    height: 22px;
    color: var(--text-muted);
    font-size: var(--text-s);
    white-space: nowrap;
  }
  .size {
    margin-left: var(--space-1);
    font-size: var(--text-xs);
    font-variant-numeric: tabular-nums;
  }
  img {
    display: block;
    height: auto;
    outline: 1px solid var(--border-strong);
  }
  .pixels {
    image-rendering: pixelated;
  }
  .stage {
    position: relative;
    display: grid;
    align-self: start;
  }
  .layer {
    grid-area: 1 / 1;
  }
  .edge {
    position: absolute;
    inset-block: 0;
    width: 2px;
    margin-left: -1px;
    background: var(--accent);
    pointer-events: none;
  }
  .over {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    margin: 0;
    opacity: 0;
    cursor: ew-resize;
  }
</style>
