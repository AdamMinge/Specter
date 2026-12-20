<script lang="ts" module>
  import type { Outcome } from '../../lib/types'
  export type View = 'failed' | 'passed' | 'skipped' | 'stopped' | 'all'
</script>

<script lang="ts">
  // Above the tests of a run: how it went, what to show of it, its reports, and running again.
  import { runTests } from '../../lib/actions'
  import * as api from '../../lib/api'
  import { duration, OUTCOME_TONE, OUTCOME_WORD, outcomes, plural } from '../../lib/format'
  import { live } from '../../lib/live.svelte'
  import { runChoices } from '../../lib/runChoices.svelte'
  import type { Run, RunDetail } from '../../lib/types'
  import { attempt, ui } from '../../lib/ui.svelte'
  import Icon from '../icons/Icon.svelte'
  import Menu from '../Menu.svelte'
  import Badge from '../ui/Badge.svelte'
  import type { ShownTest } from './TestResult.svelte'

  let {
    run,
    tests,
    views,
    viewed,
    steps = $bindable(),
    onview,
  }: {
    run: Run | RunDetail
    tests: ShownTest[]
    views: [View, string, ShownTest[]][]
    viewed: View
    steps: boolean
    onview: (view: View) => void
  } = $props()

  const own = $derived(live.run?.id === run.id) // of this window
  const going = $derived(own && run.state !== 'finished')
  const done = $derived(tests.filter((test) => test.outcome).length)
  const names = (...outcomes: Outcome[]) => tests.filter((test) => test.outcome && outcomes.includes(test.outcome)).map((test) => test.name)
  const failed = $derived(names('failed', 'error'))
  const counted = $derived(outcomes({ passed: names('passed').length, failed: failed.length, error: 0, skipped: names('skipped').length, stopped: names('stopped').length }))
  const left = $derived(going ? [] : names('stopped').filter((test) => live.suite?.tests.includes(test)))

  async function report(form: 'xml' | 'html') {
    if (ui.dialogs) {
      const answer = await attempt(() => api.saveReport(run.id, form))
      if (answer?.path) ui.say(`The report is in ${answer.path}.`, 'done')
      return
    }
    const link = document.createElement('a')
    link.href = api.reportUrl(run.id, form)
    link.download = `${run.id}.${form}`
    link.click()
  }
</script>

<div class="panel-bar">
  {#if going}
    <Badge tone="running">{run.state === 'stopping' ? 'Stopping' : 'Running'}</Badge>
    <span class="note" role="status">{done} of {tests.length} done</span>
    <progress max={tests.length} value={done} aria-label="Progress"></progress>
    <span class="grow"></span>
    <label class="note choice" title="Every action, and what the application says for its makers"><input type="checkbox" bind:checked={steps} /> Steps</label>
    <button class="btn small danger" type="button" disabled={run.state === 'stopping'} onclick={() => attempt(api.stopTests)}><Icon name="stop" size={14} /> Stop</button>
  {:else}
    {#if run.state === 'running'}<Badge tone="running">Running</Badge>
    {:else if run.state === 'interrupted'}<Badge tone="attention" pulse={false}>Interrupted</Badge>
    {:else if run.outcome}<Badge tone={OUTCOME_TONE[run.outcome]}>{OUTCOME_WORD[run.outcome]}</Badge>{/if}
    <span class="note ellipsis">
      {#if run.state === 'running'}in another Specter, with {run.app}
      {:else}{counted || 'No test has run'}{run.finished ? `, ${duration(run.finished - run.started)}` : ''}, with {run.app}{/if}
    </span>
    <span class="grow"></span>
    <label class="note choice" title="Every action, and what the application says for its makers"><input type="checkbox" bind:checked={steps} /> Steps</label>
    <Menu
      label="Report of this run"
      align="right"
      items={[
        { label: ui.dialogs ? 'Save as a page…' : 'As a page', icon: 'report', detail: 'HTML with its pictures, to send', action: () => void report('html') },
        { label: ui.dialogs ? 'Save as JUnit XML…' : 'As JUnit XML', icon: 'file', detail: 'for a CI server', action: () => void report('xml') },
      ]}><Icon name="report" size={14} /> Report</Menu
    >
    {#if failed.length > 0}
      <button class="btn small" type="button" disabled={live.busy} onclick={() => runTests(failed)}>Run failed again</button>
    {/if}
  {/if}
</div>
{#if tests.length > 0}
  <div class="second">
    <fieldset class="views">
      <legend class="visually-hidden">Tests to show</legend>
      {#each views as [name, label, list] (name)}
        <label class:on={viewed === name}><input class="visually-hidden" type="radio" name="view" value={name} checked={viewed === name} onchange={() => onview(name)} />{label} <span class="count {name}" class:zero={list.length === 0}>{list.length}</span></label>
      {/each}
    </fieldset>
    {#if runChoices.on.length > 0 && !going}
      <span class="chips" role="group" aria-label="How the next tests are run">
        {#each runChoices.on as choice (choice.icon)}
          <span class="chip"><Icon name={choice.icon} size={12} /> <span class="ellipsis" title={choice.text}>{choice.text}</span>
            <button type="button" aria-label="Turn off: {choice.text}" title="Turn it off" onclick={choice.off}><Icon name="x" size={10} /></button></span>
        {/each}
      </span>
    {/if}
  </div>
{/if}
{#if run.message}<p class="banner error" role="alert">{run.message}</p>{/if}
{#if left.length > 0}
  <p class="banner warning">
    {run.state === 'interrupted' ? 'This run was cut off: Specter ended before its tests did.' : 'This run was stopped.'}
    {left.length === 1 ? 'One test did' : `${left.length} tests did`} not come to an end.
    <button class="link" type="button" disabled={live.busy} onclick={() => runTests(left)}>Run {plural(left.length, 'test')} now</button>
  </p>
{/if}

<style>
  .note {
    font-size: var(--text-s);
  }
  .choice {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: 6px;
    color: var(--text-muted);
  }
  progress {
    width: 10rem;
    accent-color: var(--accent);
  }
  .btn {
    flex: none;
  }
  .banner {
    flex: none;
    margin: var(--space-2) var(--space-3);
    padding: var(--space-2) var(--space-3);
    font-size: var(--text-s);
    overflow-wrap: anywhere;
  }
  .second {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1) var(--space-3);
    border-bottom: 1px solid var(--border);
  }
  .views {
    display: flex;
    flex: none;
    gap: var(--space-1);
    margin: 0;
    padding: 0;
    border: 0;
  }
  .views label {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 1px 10px;
    border: 1px solid transparent;
    border-radius: var(--radius-pill);
    color: var(--text-muted);
    font-size: var(--text-s);
    cursor: pointer;
  }
  .views label:hover {
    background: var(--hover-bg);
  }
  .views label.on {
    border-color: var(--accent-border);
    background: var(--accent-soft);
    color: var(--text);
  }
  .views label:focus-within {
    outline: 2px solid var(--accent);
  }
  .count {
    font-variant-numeric: tabular-nums;
  }
  .count.failed:not(.zero) {
    color: var(--tone-bad-fg);
  }
  .count.passed:not(.zero) {
    color: var(--tone-done-fg);
  }
  .chips {
    display: flex;
    flex: 1;
    justify-content: flex-end;
    gap: var(--space-1);
    min-width: 0;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    padding: 1px 4px 1px 8px;
    border: 1px solid var(--accent-border);
    border-radius: var(--radius-pill);
    background: var(--accent-soft);
    font-size: var(--text-xs);
    white-space: nowrap;
  }
  .chip button {
    display: grid;
    flex: none;
    place-items: center;
    width: 16px;
    height: 16px;
    padding: 0;
    border: 0;
    border-radius: 50%;
    background: none;
    color: var(--text-muted);
    cursor: pointer;
  }
  .chip button:hover {
    background: var(--surface-3);
    color: var(--text);
  }
</style>
