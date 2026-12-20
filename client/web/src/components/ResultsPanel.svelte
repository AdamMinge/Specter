<script lang="ts">
  // The runs of the suite's tests: the one that goes on, and the earlier ones.
  import { tick, untrack } from 'svelte'
  import { runTests } from '../lib/actions'
  import * as api from '../lib/api'
  import { attemptsOf, isProblem } from '../lib/reported'
  import { live } from '../lib/live.svelte'
  import { isFailed, results } from '../lib/results.svelte'
  import { rows } from '../lib/rows'
  import type { Run, RunDetail } from '../lib/types'
  import { messageOf, ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import Entries from './results/Entries.svelte'
  import RunHead, { type View } from './results/RunHead.svelte'
  import RunList from './results/RunList.svelte'
  import TestResult, { type ShownTest } from './results/TestResult.svelte'
  import EmptyState from './ui/EmptyState.svelte'
  import Split from './ui/Split.svelte'

  let chosen = $state<string | null>(null) // null: the newest
  let detail = $state.raw<RunDetail | null>(null)
  let problem = $state('')
  /** The tests that are not as they come: failed ones open, the others closed. */
  let turned = $state.raw<ReadonlySet<string>>(new Set())
  let view = $state<View | null>(null) // null: what failed, when something did
  let steps = $state(false)
  let beside = $state<boolean | null>(null) // what was outside of the tests; null: open when something failed there

  const suitePath = $derived(live.suite?.path)
  const run = $derived(live.run)
  const runs = $derived(results.runs)
  const id = $derived(chosen ?? run?.id ?? runs[0]?.id ?? null)
  const going = $derived(run !== null && run.state !== 'finished' ? run : null)

  // A new run is what one wants to see, wherever it was started; and nothing here is for another suite.
  const runId = $derived(run?.id)
  $effect.pre(() => {
    void runId
    void suitePath
    chosen = null
    problem = ''
  })
  $effect.pre(() => {
    void suitePath
    detail = null
  })

  // The whole run once, and once more when it has ended; in between, each test when it has ended.
  const goes = $derived(going?.id === id)
  let asked = new Set<string>()
  $effect(() => {
    const [wantedId, unfinished] = [id, goes]
    if (!suitePath || wantedId === null) return
    let wanted = true
    api.result(wantedId).then(
      (found) => {
        if (!wanted) return
        asked = new Set(found.tests.filter((test) => test.outcome).map((test) => test.name))
        detail = found
        problem = ''
      },
      (error) => {
        if (!wanted) return
        asked = new Set()
        // a run that has just begun has nothing on the disk yet
        detail = unfinished && live.run ? blank(live.run) : null
        if (!unfinished) problem = messageOf(error)
      },
    )
    return () => (wanted = false)
  })
  const blank = (begun: Run): RunDetail => ({
    ...begun,
    counts: { passed: 0, failed: 0, error: 0, stopped: 0, skipped: 0 },
    entries: [],
    tests: begun.tests.map((test) => ({ ...test, entries: [], tags: [], output: '' })),
  })
  $effect(() => {
    if (!going || detail?.id !== going.id) return
    const of = going.id
    for (const { name } of going.tests.filter((test) => test.outcome && !asked.has(test.name))) {
      asked.add(name)
      api.testResult(of, name).then(
        (found) => {
          if (detail?.id === of) detail = { ...detail, tests: detail.tests.map((test) => (test.name === name ? found : test)) }
        },
        () => {}, // it comes with the whole run
      )
    }
  })

  /** The run that is shown: until another one is there, the one before stays, so that nothing flickers. */
  const shown = $derived<Run | RunDetail | null>(run?.id === id ? run : detail)
  const entriesOf = $derived(detail?.id === shown?.id ? detail : null)
  const tests = $derived.by((): ShownTest[] => {
    const known = new Map(entriesOf?.tests.map((test) => [test.name, test]))
    return (shown?.tests ?? []).map((test) => ({ ...known.get(test.name), ...test }))
  })
  const outside = $derived(attemptsOf(entriesOf?.entries ?? [])[0]?.entries ?? [])
  const views = $derived.by(() => {
    const all: [View, string, ShownTest[]][] = [
      ['failed', 'Failed', tests.filter((t) => isFailed(t.outcome))],
      ['passed', 'Passed', tests.filter((t) => t.outcome === 'passed')],
      ['skipped', 'Skipped', tests.filter((t) => t.outcome === 'skipped')],
      ['stopped', 'Stopped', tests.filter((t) => t.outcome === 'stopped')],
      ['all', 'All', tests],
    ]
    return all.filter(([name, , list]) => list.length > 0 || (name !== 'skipped' && name !== 'stopped'))
  })
  const viewed = $derived<View>(views.some(([name]) => name === view) ? view! : going?.id === shown?.id || !tests.some((t) => isFailed(t.outcome)) ? 'all' : 'failed')
  const listed = $derived(views.find(([name]) => name === viewed)![2])

  // Another run is looked at: as it comes, or where one came from.
  let cameFrom: { run: string; test: string } | null = null
  const shownId = $derived(shown?.id)
  $effect.pre(() => {
    const now = shownId
    untrack(() => {
      const from = cameFrom && cameFrom.run === now ? cameFrom.test : null
      view = beside = cameFrom = null
      turned = new Set()
      if (from) open(from)
    })
  })

  /** Show a test of this run, opened. */
  function open(name: string) {
    const test = tests.find((one) => one.name === name)
    if (!test) return
    if (!isFailed(test.outcome)) [view, turned] = ['all', new Set([...turned, name])]
    else {
      if (view !== 'all') view = null
      turned = new Set([...turned].filter((one) => one !== name))
    }
    void tick().then(() => document.getElementById(`result-${name}`)?.scrollIntoView?.({ block: 'nearest' }))
  }
  function goTo(to: string, test: string) {
    if (to === shown?.id) return open(test)
    cameFrom = { run: to, test }
    chosen = to
  }
  $effect(() => {
    if (!results.wanted) return
    const { run: to, test } = results.wanted
    untrack(() => {
      results.wanted = null
      goTo(to, test)
    })
  })
  /** What the newest run says nothing about: it does not mean that all is well. */
  const elsewhere = $derived(!goes && id === (run?.id ?? runs[0]?.id) ? results.failed.filter((name) => !tests.some((test) => test.name === name)) : [])
  const NAMED = 3
  function toggle(name: string) {
    const next = new Set(turned)
    if (!next.delete(name)) next.add(name)
    turned = next
  }
  function lookAt(test: string, at: number | null) {
    if (entriesOf) ui.timeline = { run: entriesOf, test, at }
  }
  const NONE: Record<View, string> = { failed: 'No test failed.', passed: 'No test passed.', skipped: '', stopped: '', all: '' }
</script>

<section class="panel" aria-label="Results">
  {#if !live.suite}
    <EmptyState icon="checks" title="No suite is open">
      <p class="start"><button class="btn primary" type="button" onclick={() => (ui.dialog = 'suite')}>Open or create a suite…</button></p>
    </EmptyState>
  {:else if id === null}
    <EmptyState icon="checks" title="No results yet">
      <p>Every run of the suite's tests is kept here, with its checks and pictures.</p>
      <p class="start"><button class="btn primary" type="button" disabled={live.busy || live.suite.tests.length === 0} onclick={() => runTests(null)}>Run tests</button></p>
    </EmptyState>
  {:else}
    <Split name="runs" initial={230} min={160} rest={360} label="Width of the list of runs">
      {#snippet first()}<RunList {runs} chosen={id} {going} onchoose={(to) => (chosen = to)} />{/snippet}
      {#snippet second()}
        <div class="panel">
          {#if shown}<RunHead run={shown} {tests} {views} {viewed} bind:steps onview={(to) => (view = to)} />{/if}
          {#if problem || results.problem}<p class="banner error">{problem || results.problem}</p>{/if}
          {#if elsewhere.length > 0}
            <p class="elsewhere muted">
              Not in this run, and failed the last time:
              {#each elsewhere.slice(0, NAMED) as name (name)}<button class="link mono" type="button" title="Show the run in which it failed" onclick={() => goTo(results.last(name)!.run!, name)}>{name}</button>{' '}{/each}
              {#if elsewhere.length > NAMED}and {elsewhere.length - NAMED} more{/if}
              <button class="btn small quiet" type="button" disabled={live.busy} onclick={() => runTests(elsewhere)}>{elsewhere.length === 1 ? 'Run it' : `Run these ${elsewhere.length}`}</button>
            </p>
          {/if}
          {#if shown}
            <div class="panel-body" use:rows={{ row: '.test > .head' }}>
              {#if outside.length > 0}
                {@const open = beside ?? (outside.some(({ entry }) => isProblem(entry)) || shown.message !== '')}
                <div class="outside">
                  <button class="link" type="button" aria-expanded={open} onclick={() => (beside = !open)}><Icon name={open ? 'chevron-down' : 'chevron-right'} size={14} /> Before and after the tests</button>
                  {#if open}<Entries run={shown.id} entries={outside} {steps} />{/if}
                </div>
              {/if}
              {#each listed as test (test.name)}
                <TestResult
                  {test}
                  run={shown.id}
                  past={results.history[test.name] ?? []}
                  current={run?.id === shown.id && run.current === test.name}
                  open={isFailed(test.outcome) !== turned.has(test.name)}
                  {steps}
                  ontoggle={() => toggle(test.name)}
                  onrun={(to) => goTo(to, test.name)}
                  onlook={(at) => lookAt(test.name, at)}
                />
              {:else}
                {#if tests.length > 0}<p class="none muted">{NONE[viewed]}</p>{/if}
              {/each}
            </div>
          {/if}
        </div>
      {/snippet}
    </Split>
  {/if}
</section>

<style>
  .start {
    margin-top: var(--space-3);
  }
  .banner {
    margin: var(--space-2) var(--space-3);
    font-size: var(--text-s);
  }
  .none {
    padding: var(--space-4) var(--space-3);
    font-size: var(--text-s);
  }
  .elsewhere {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 var(--space-2);
    padding: 2px var(--space-3);
    border-bottom: 1px solid var(--border);
    font-size: var(--text-s);
  }
  .outside {
    padding: var(--space-1) 0;
    border-bottom: 1px solid var(--border);
  }
  .outside .link {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 3px var(--space-3);
    color: var(--text-muted);
    font-size: var(--text-s);
  }
</style>
