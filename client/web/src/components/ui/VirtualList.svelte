<script lang="ts" generics="T">
  // A long list of rows of one height: only those that can be seen are in the page.
  import type { Snippet } from 'svelte'

  let {
    items,
    height,
    key,
    row,
  }: { items: T[]; height: number; key: (item: T) => string | number; row: Snippet<[T, number]> } = $props()

  const MARGIN = 12 // rows above and below what is seen

  let box = $state<HTMLElement>()
  let top = $state(0)
  let seen = $state(600) // until it is measured (and where there is no layout, in tests)

  const start = $derived(Math.max(0, Math.min(Math.floor(top / height), items.length) - MARGIN))
  const end = $derived(Math.min(items.length, Math.ceil((top + seen) / height) + MARGIN))

  $effect(() => {
    if (!box) return
    const observer = new ResizeObserver(() => (seen = box?.clientHeight || seen))
    observer.observe(box)
    return () => observer.disconnect()
  })

  /** Scroll as little as needed to have the row in view. */
  export function show(index: number): void {
    if (!box || index < 0) return
    const at = index * height
    if (at < box.scrollTop) box.scrollTop = at
    else if (at + height > box.scrollTop + box.clientHeight) box.scrollTop = at + height - box.clientHeight
  }
  /** The place between the rows (0: before the first) that is nearest to a height in the window. */
  export function gapAt(y: number): number {
    if (!box) return 0
    return Math.max(0, Math.min(Math.round((y - box.getBoundingClientRect().top + box.scrollTop) / height), items.length))
  }
  /** Scroll on while something is held above the first row one sees, or below the last one. */
  export function scrollTowards(y: number): void {
    if (!box) return
    const { top: above, bottom } = box.getBoundingClientRect()
    if (y < above + height / 2) box.scrollTop -= height / 2
    else if (y > bottom - height / 2) box.scrollTop += height / 2
  }
  export function rowsInView(): number {
    return Math.max(1, Math.floor(seen / height) - 1)
  }
</script>

<div class="box" bind:this={box} onscroll={() => (top = box?.scrollTop ?? 0)} role="presentation">
  <div class="all" style:height="{items.length * height}px" role="presentation">
    <div class="some" style:transform="translateY({start * height}px)" role="presentation">
      {#each items.slice(start, end) as item, i (key(item))}
        {@render row(item, start + i)}
      {/each}
    </div>
  </div>
</div>

<style>
  .box {
    flex: 1;
    min-height: 0;
    width: 100%;
    overflow: auto;
  }
  .all {
    position: relative;
    min-width: 100%;
  }
  .some {
    position: absolute;
    inset: 0 0 auto;
  }
</style>
