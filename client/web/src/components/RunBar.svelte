<script lang="ts">
  // The bar over the editor: running the test that is open, stepping through it, and what became of it.
  import { canOpen, runFresh, runTest } from '../lib/actions'
  import * as api from '../lib/api'
  import { debug } from '../lib/debug.svelte'
  import { files } from '../lib/files.svelte'
  import { plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { readable } from '../lib/query'
  import type { Control, Failure } from '../lib/types'
  import { attempt } from '../lib/ui.svelte'
  import FixObject from './FixObject.svelte'
  import Icon from './icons/Icon.svelte'
  import type { IconName } from './icons/icons'
  import Menu from './Menu.svelte'

  let { test, warnings, onwarnings }: { test: string | null; /** How many the open file has. */ warnings: number; onwarnings: () => void } = $props()

  const script = $derived(live.script)
  const current = $derived(files.current)
  const failures = $derived(script.failures)
  const message = $derived(readable(script.message))

  /** Right after a step the buttons are there already, and the script does not listen yet. */
  const step = (command: Control) => debug.paused && control(command)
  const control = (command: Control) => attempt(() => api.control(command))
  const STEPS: [Control, IconName, string, string][] = [
    ['next', 'step-over', 'Step over', 'F10'],
    ['step', 'step-into', 'Step into', 'F11'],
    ['finish', 'step-out', 'Step out', 'Shift+F11'],
  ]
  const PLACES = 3
  /** Where it failed, each line once. */
  const places = $derived([...new Map(failures.filter((f) => canOpen(f.file)).map((f) => [`${f.file}:${f.line}`, f])).values()])
  const placeName = ({ file, line }: Failure) => (file === current ? `line ${line}` : `${file}:${line}`)
  const missing = $derived(failures.find((failure) => failure.missing)?.missing)
</script>

<div class="panel-bar">
  {#if script.state !== 'idle'}
    {#if debug.standing && script.state !== 'stopping'}
      <button class="btn small primary" type="button" title="Go on (F5)" onclick={() => step('resume')}><Icon name="play" size={14} /> Resume</button>
      {#each STEPS as [command, icon, label, key] (command)}
        <button class="icon-btn" type="button" aria-label={label} title="{label} ({key})" onclick={() => step(command)}><Icon name={icon} /></button>
      {/each}
    {:else}
      <button class="btn small" type="button" disabled={script.state === 'stopping'} onclick={() => control('pause')}><Icon name="pause" size={14} /> Pause</button>
    {/if}
    <button class="btn small danger" type="button" disabled={script.state === 'stopping'} onclick={() => control('stop')}><Icon name="stop" size={14} /> {script.state === 'stopping' ? 'Stopping…' : 'Stop'}</button>
    <span class="muted note ellipsis" role="status">{script.name} {debug.standing ? `is paused${debug.reason === 'breakpoint' ? ' at a breakpoint' : ''}` : 'is running'}</span>
  {:else}
    <button class="btn small" type="button" disabled={!test || live.busy} title="Run the test in the open application, as it is now (F5); it stops at breakpoints" onclick={() => test && runTest(test)}><Icon name="play" size={14} /> Run</button>
    {#if test}
      <Menu
        label="Where to run {test}"
        items={[
          { label: 'In the open application', icon: 'window', detail: live.connected ? 'as it is now, F5' : 'F5', disabled: live.busy, action: () => void runTest(test) },
          { label: 'In a fresh application', icon: 'refresh', detail: 'started for it, Ctrl+F5', disabled: live.busy, action: () => void runFresh(test) },
        ]}
      />
    {/if}
    <button class="btn small quiet" type="button" disabled={!test || live.busy} title="Run the test and pause at its first line" onclick={() => test && runTest(test, true)}><Icon name="step-into" size={14} /> Step through</button>
    {#if script.outcome && script.name === test}
      <span class="note {script.outcome} ended" role="status">
        <span class="ellipsis" title={message}>{script.outcome === 'passed' ? 'Passed' : script.outcome === 'stopped' ? 'Stopped' : script.outcome === 'skipped' ? 'Skipped' : message || script.outcome}</span>
        {#each places.slice(0, PLACES) as place (placeName(place))}<button class="link" type="button" title={place.text} onclick={() => files.open(place.file, place.line, { ofRun: true })}>{placeName(place)}</button>{/each}
        {#if places.length > PLACES}<span>and {places.length - PLACES} more</span>{/if}
      </span>
      {#if missing}<FixObject query={missing} test={script.name} again={(name) => void runTest(name)} offer={false} />{/if}
    {/if}
  {/if}
  <span class="grow"></span>
  {#if current}
    {#if warnings > 0}
      <button class="btn small quiet warnings" type="button" aria-label="{plural(warnings, 'warning')} in {current}" title="{plural(warnings, 'place')} in the file that cannot work. Go to the first; F4: to the next" onclick={onwarnings}><Icon name="alert" size={14} /> {warnings}</button>
    {/if}
    <span class="mono name ellipsis" title={current}>{current}</span>
    <button class="btn small quiet" type="button" disabled={!files.isDirty(current)} title="Save (Ctrl+S)" onclick={() => files.save(current)}><Icon name="save" size={14} /> Save</button>
  {/if}
  <button class="icon-btn" type="button" aria-label="Debugger" aria-pressed={debug.shown} title="Debugger: breakpoints, and expressions to watch" onclick={() => debug.toggle()}><Icon name="bug" /></button>
</div>

<style>
  .panel-bar > :global(:not(.note, .name, .grow)) {
    flex: none;
  }
  .note {
    flex-shrink: 20; /* before the name of the file does: the whole text is under its line as well */
    min-width: 0;
    font-size: var(--text-s);
  }
  .ended {
    display: inline-flex;
    gap: var(--space-2);
  }
  .ended .link,
  .ended .link ~ span {
    flex: none;
  }
  .note.failed,
  .note.error {
    color: var(--tone-bad-fg);
  }
  .note.passed {
    color: var(--tone-done-fg);
  }
  .warnings {
    padding: 2px 6px;
    color: var(--tone-attention-fg);
  }
  .name {
    color: var(--text-muted);
    font-size: var(--text-s);
  }
</style>
