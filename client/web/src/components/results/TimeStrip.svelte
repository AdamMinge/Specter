<script lang="ts">
  // A test from its beginning to its end: where the time went, its cases, and where it failed. For the eye and the
  // pointer; the list of steps beside it says the same to everybody else.
  import { type Case, isProblem, type Placed } from '../../lib/reported'

  let { entries, cases, chosen, onchoose }: { entries: Placed[]; cases: Case[]; /** Its place in the entries of the test. */ chosen: number; onchoose: (at: number) => void } = $props()

  const WIDTH = 1000
  const MARKS = 8 // of the scale, at most
  const STEPS = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300, 600, 1800, 3600]

  const begin = $derived(entries[0]?.entry.t ?? 0)
  const length = $derived(Math.max(0.05, (entries.at(-1)?.entry.t ?? 0) - begin))
  const part = (t: number) => Math.max(0, Math.min(1, (t - begin) / length))
  const percent = (t: number) => `${(part(t) * 100).toFixed(2)}%`
  const lines = (which: (placed: Placed) => boolean) => entries.filter(which).map(({ entry }) => `M${(part(entry.t) * WIDTH).toFixed(1)} 0v20`).join('')
  const spans = $derived(cases.filter((one) => one.name && one.entries.length > 0))
  const at = $derived(entries.find((placed) => placed.at === chosen)?.entry.t ?? begin)
  const step = $derived(STEPS.find((seconds) => length / seconds <= MARKS) ?? 7200)
  const scale = $derived(Array.from({ length: Math.floor(length / step) + 1 }, (_, i) => i * step))
  const written = (seconds: number) => (step < 1 ? `${seconds.toFixed(step < 0.1 ? 2 : 1)} s` : seconds < 60 ? `${seconds} s` : `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`)

  function onclick(event: MouseEvent) {
    const box = (event.currentTarget as HTMLElement).getBoundingClientRect()
    const t = begin + ((event.clientX - box.left) / box.width) * length
    let nearest = entries[0]
    // Of several at the same place a failure is what one aims at.
    const far = ({ entry }: Placed) => Math.abs(entry.t - t) - (isProblem(entry) ? (6 / box.width) * length : 0)
    for (const placed of entries) if (far(placed) < far(nearest)) nearest = placed
    if (nearest) onchoose(nearest.at)
  }
</script>

<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (see above) -->
<div class="strip" aria-hidden="true" {onclick}>
  {#if spans.length > 0}
    <div class="cases">
      {#each spans as one, i (i)}
        {@const from = one.entries[0].entry.t}
        <span class="case" class:bad={one.problems > 0} style:left={percent(from)} style:width="{((one.entries.at(-1)!.entry.t - from) / length) * 100}%" title={one.name}>{one.name}</span>
      {/each}
    </div>
  {/if}
  <div class="track">
    <svg viewBox="0 0 {WIDTH} 20" preserveAspectRatio="none">
      <path class="other" d={lines(({ entry }) => !isProblem(entry) && entry.kind !== 'pass')} />
      <path class="pass" d={lines(({ entry }) => entry.kind === 'pass')} />
      <path class="fail" d={lines(({ entry }) => isProblem(entry))} />
    </svg>
    <span class="now" style:left={percent(at)}></span>
  </div>
  <div class="scale">{#each scale as seconds (seconds)}<span style:left="{(seconds / length) * 100}%">{written(seconds)}</span>{/each}</div>
</div>

<style>
  .strip {
    flex: none;
    margin: var(--space-2) var(--space-5) 0;
    cursor: pointer;
  }
  .cases {
    position: relative;
    height: 18px;
  }
  .case {
    position: absolute;
    min-width: 3px;
    height: 16px;
    padding: 0 4px;
    overflow: hidden;
    border-radius: 3px;
    background: var(--surface-3);
    font-size: 10px;
    line-height: 16px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .case.bad {
    background: var(--tone-bad-bg);
    color: var(--tone-bad-fg);
  }
  .track {
    position: relative;
    height: 22px;
    border-radius: 3px;
    background: var(--surface-inset);
    box-shadow: inset 0 0 0 1px var(--border);
  }
  svg {
    display: block;
    width: 100%;
    height: 100%;
  }
  path {
    fill: none;
    stroke: var(--text-muted);
    stroke-width: 1.500px;
    vector-effect: non-scaling-stroke;
  }
  .pass {
    stroke: var(--tone-done-fg);
  }
  .fail {
    stroke: var(--tone-bad-fg);
    stroke-width: 4px;
  }
  .now {
    position: absolute;
    top: -3px;
    bottom: -3px;
    width: 8px;
    margin-left: -4px;
    border: 2px solid var(--accent);
    border-radius: 4px;
  }
  .scale {
    position: relative;
    height: 18px;
    color: var(--text-muted);
    font-size: 10px;
  }
  .scale span {
    position: absolute;
    transform: translateX(-50%);
    white-space: nowrap;
  }
</style>
