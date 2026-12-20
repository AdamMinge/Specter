<script lang="ts">
  // The suite's files, the editor and the debugger.
  import { onMount, untrack } from 'svelte'
  import { canOpen, fixObject, runTest } from '../lib/actions'
  import * as api from '../lib/api'
  import { checkWhileTyping } from '../lib/checks.svelte'
  import { debug } from '../lib/debug.svelte'
  import { Editor, type ScriptCall } from '../lib/editor'
  import { files } from '../lib/files.svelte'
  import { live } from '../lib/live.svelte'
  import { search } from '../lib/search.svelte'
  import { attempt, ui } from '../lib/ui.svelte'
  import DebugPane from './DebugPane.svelte'
  import BreakpointDialog from './dialogs/BreakpointDialog.svelte'
  import FilesPane from './FilesPane.svelte'
  import RunBar from './RunBar.svelte'
  import SearchPane from './SearchPane.svelte'
  import EmptyState from './ui/EmptyState.svelte'
  import Split from './ui/Split.svelte'

  let host = $state<HTMLElement>()
  let editor = $state.raw<Editor>()
  /** The breakpoint whose condition is asked for. */
  let asked = $state<{ file: string; line: number; condition: string } | null>(null)
  let calls: ScriptCall[] = []
  let names: string[] = []

  const suite = $derived(live.suite)
  const script = $derived(live.script)
  const active = $derived(script.state !== 'idle')
  const current = $derived(files.current)
  const test = $derived(current?.startsWith('test_') ? current.slice(0, -3) : null)

  onMount(() => {
    api.scriptApi().then(
      (found) => (calls = found),
      () => {}, // completion is a help, not a need
    )
  })
  $effect(() => {
    if (!suite) return
    api.names().then(
      (found) => (names = found.map((entry) => entry.symbol)),
      () => {},
    )
  })

  $effect(() => {
    if (!host) return
    const made = new Editor(host, {
      label: 'Editor',
      onChange: (text) => files.current && files.edit(files.current, text),
      onBreakpoints: (points) => files.current && void attempt(() => api.setBreakpoints(files.current!, points, made.text)),
      onCondition: (line, condition) => files.current && (asked = { file: files.current, line, condition }),
      onSave: () => files.current && void files.save(files.current),
      onFix: (query) => {
        const { name } = live.script
        fixObject(query, () => void runTest(name))
      },
      hints: () => ({ calls, names }),
      paused: {
        line: () => (debug.paused && debug.place?.file === files.current ? debug.place.line : null),
        value: (expression) => debug.value(expression),
      },
    })
    editor = made
    files.inserter = (text) => made.insertLines(text)
    files.renamed = (old, name) => made.rename(old, name)
    files.selected = () => made.selected
    return () => {
      files.inserter = files.renamed = files.selected = null
      editor = undefined
      made.destroy()
    }
  })
  // Another suite is open: nothing of the old one's files may come back.
  const path = $derived(suite?.path)
  $effect(() => {
    void path
    untrack(() => editor?.forget())
  })
  // In this order: the text, then what belongs to its lines.
  $effect(() => {
    const buffer = files.buffer
    if (editor && buffer) editor.show(buffer.name, buffer.text)
  })
  $effect(() => {
    const points = (current && live.breakpoints[current]) || []
    const nowhere = 'There is no code at or after this line.'
    editor?.setBreakpoints(points.map((point) => ({ ...point, error: point.error || (point.at ? '' : nowhere) })))
  })
  // The debugger's lines are those of the texts that were started: this comes before anything that names one of them.
  $effect(() => {
    if (active) untrack(() => editor?.scriptBegins())
  })
  // Not with every letter one types: the view would jump back to the line.
  const inEditor = $derived(files.buffer?.name)
  const line = $derived(active && script.file === current ? script.line : null)
  $effect(() => {
    void inEditor
    editor?.setRunning(line)
  })
  const failures = $derived(script.failures)
  $effect(() => {
    if (inEditor) editor?.setFailures(failures.filter((failure) => failure.file === inEditor))
  })
  // A test that failed shows where; the cursor and the focus stay with whoever works on something else meanwhile.
  const failedAt = $derived(!active && failures[0] ? `${failures[0].file}:${failures[0].line}` : '')
  $effect(() => {
    if (!failedAt) return
    untrack(() => {
      const [{ file, line }] = failures
      if (files.current === `${script.name}.py` && canOpen(file)) void files.open(file, line, { ofRun: true, quiet: true })
    })
  })
  const checks = checkWhileTyping()
  $effect(() => {
    // Not those of another file, which is about to be shown or was just now.
    if (checks.found && checks.file === inEditor) editor?.setFindings(checks.found)
  })
  let jumped = 0
  $effect(() => {
    const jump = files.jump
    if (!editor || !jump || jump.n === jumped || files.buffer?.name !== jump.file) return
    jumped = jump.n
    const line = jump.ofRun ? editor.lineNow(jump.line) : jump.line
    if (jump.quiet) editor.reveal(line)
    else editor.goTo(line, jump.word)
  })
  // Where the debugger stops is what one wants to see; until it goes on one can look at other files.
  $effect(() => {
    const { state, file } = live.script
    if (state !== 'paused' || !file) return
    untrack(() => {
      if (file !== files.current && suite?.files.some((f) => f.name === file)) void files.open(file)
    })
  })

  function setCondition(condition: string) {
    if (!asked) return
    if (asked.file === current) editor?.setCondition(asked.line, condition)
    else void debug.setCondition(asked.file, asked.line, condition)
  }
</script>

<section class="panel" aria-label="Tests">
  {#if !suite}
    <EmptyState icon="folder" title="No suite is open">
      <p>A suite is a folder with tests, the names of the objects they use, and their results.</p>
      <p class="start"><button class="btn primary" type="button" onclick={() => (ui.dialog = 'suite')}>Open or create a suite…</button></p>
    </EmptyState>
  {:else}
    <Split name="files" initial={220} min={150} rest={360} label="Width of the list of files">
      {#snippet first()}
        {#if search.open}<SearchPane />{/if}
        <!-- It stays: what is chosen, and how far one has scrolled. -->
        <div class="files" hidden={search.open}>{#key path}<FilesPane {suite} />{/key}</div>
      {/snippet}
      {#snippet second()}
        <div class="panel">
          <RunBar {test} warnings={checks.file === current ? (checks.found?.length ?? 0) : 0} onwarnings={() => editor?.goToFirstFinding()} />
          {#if current && files.isChangedElsewhere(current)}
            <p class="banner warning" role="alert">
              <span>{current} was changed by another program, and your text is not saved.</span>
              <button class="link" type="button" onclick={() => files.showDifference(current)}>Show what differs</button>
              <button class="link" type="button" onclick={() => files.takeTheirs(current)}>Take the one on the disk</button>
              <button class="link" type="button" onclick={() => files.keepMine(current)}>Keep mine</button>
            </p>
          {/if}
          <div class="panel-body split">
            <Split name="debugger" sized="second" initial={320} min={200} rest={300} label="Width of the debugger" only={debug.shown ? null : 'first'}>
              {#snippet first()}
                <div class="host" class:none={!files.buffer} bind:this={host}></div>
                {#if !files.buffer}
                  <EmptyState icon="file" title={suite.tests.length === 0 ? 'No tests yet' : 'No file is open'}>
                    {#if suite.tests.length === 0}
                      <p>Record one and save it, or <button class="link" type="button" onclick={() => (ui.dialog = 'newtest')}>write one</button>.</p>
                    {:else}
                      <p>Choose a file on the left.</p>
                    {/if}
                  </EmptyState>
                {/if}
              {/snippet}
              {#snippet second()}<DebugPane oncondition={({ file, line, condition }) => (asked = { file, line, condition })} />{/snippet}
            </Split>
          </div>
        </div>
      {/snippet}
    </Split>
  {/if}
</section>

{#if asked}
  <BreakpointDialog place={asked.file === current ? `line ${asked.line}` : `${asked.file}:${asked.line}`} condition={asked.condition} onset={setCondition} onclose={() => (asked = null)} />
{/if}

<style>
  .start {
    margin-top: var(--space-3);
  }
  .files {
    width: 100%;
    min-width: 0;
  }
  .banner {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-3);
    margin: var(--space-2) var(--space-3);
    padding: var(--space-2) var(--space-3);
    font-size: var(--text-s);
  }
  .split {
    display: flex;
    overflow: hidden;
  }
  .host {
    width: 100%;
    min-width: 0;
    overflow: hidden;
  }
  .host.none {
    display: none;
  }
  .host + :global(.empty) {
    flex: 1;
    align-content: start;
  }
</style>
