<script lang="ts">
  // The recording: its steps on the left, the script they make on the right.
  import { tick, untrack } from 'svelte'
  import { add, discardRecording, record, redo, replay, stopRecording, undo } from '../lib/actions'
  import * as api from '../lib/api'
  import { files } from '../lib/files.svelte'
  import { plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { steps } from '../lib/steps.svelte'
  import { attempt, ui } from '../lib/ui.svelte'
  import CodeView from './CodeView.svelte'
  import Icon from './icons/Icon.svelte'
  import ReplayResult from './ReplayResult.svelte'
  import StepList from './StepList.svelte'
  import EmptyState from './ui/EmptyState.svelte'
  import Split from './ui/Split.svelte'

  let commenting = $state(false)
  let text = $state('')
  let script = $state('')
  let list = $state<StepList>()

  const recorder = $derived(live.recorder)
  const events = $derived(live.events)
  const recording = $derived(recorder.state === 'recording')
  const idle = $derived(!live.busy)
  const chosen = $derived(steps.chosen.length)
  const replaying = $derived(live.script.state !== 'idle' && live.script.file.startsWith('<'))
  // What became of the steps the last time. The marks at the steps stay when the words are put away.
  const result = $derived(recorder.replay)
  const failures = $derived(result?.failures ?? [])
  const failedSteps = $derived(new Map(failures.filter((f) => f.seq !== null).map((f) => [f.seq, f.text])))
  const placeOf = (seq: number | null) => events.findIndex((event) => event.seq === seq) + 1 // 0: it is not there (any more)
  let dismissed = $state(false)
  $effect(() => {
    if (result === null || result.outcome === '') dismissed = false
  })
  $effect(() => {
    const at = placeOf(result?.step ?? null)
    if (replaying && at > 0) list?.reveal(at - 1)
  })
  const told = $derived(result !== null && result.outcome !== '' && !dismissed && !replaying && !recording)
  // The first step that failed comes into view, once the words above have taken their room.
  const firstFailed = $derived(result?.outcome ? (failures.find((f) => f.seq !== null)?.seq ?? null) : null)
  $effect(() => {
    if (!told || firstFailed === null) return
    const at = untrack(() => placeOf(firstFailed))
    if (at > 0) void tick().then(() => list?.reveal(at - 1))
  })
  const openTest = $derived(files.current?.startsWith('test_') ? files.current : null)

  let scripts = 0
  let answered = 0
  // The script is the server's; asked for again after every change, but not for every key one types.
  $effect(() => {
    void events
    void live.suite
    const asked = ++scripts
    const timer = setTimeout(async () => {
      try {
        const found = events.length === 0 ? '' : (await api.recordedScript()).script
        if (asked > answered) [script, answered] = [found, asked] // an older answer may come later
      } catch {
        // the object map of the suite cannot be read: saving says so
      }
    }, 150)
    return () => clearTimeout(timer)
  })
  $effect(() => {
    if (recording) list?.reveal(events.length - 1)
  })

  async function comment() {
    if (text.trim() && !(await add({ action: 'comment', args: { text: text.trim() } }))) return
    commenting = false
    text = ''
  }
  function save() {
    if (live.suite) ui.dialog = 'save'
    else [ui.dialog, ui.next] = ['suite', 'save']
  }
  async function insert() {
    const test = openTest
    // `names.py` gets the new objects, and must not have changes that are only in the editor.
    if (!test || !(await files.save('names.py'))) return
    const answer = await attempt(api.snippet)
    if (!answer) return
    ui.panel = 'tests'
    const where = files.insert(test, answer.text)
    ui.say(`The steps are in ${test}, ${where}. The file is not saved yet.`, 'done')
  }
  const focus = (input: HTMLInputElement) => {
    input.focus()
    input.select()
  }
</script>

<section class="panel" aria-label="Recorder">
  <div class="panel-bar">
    {#if recording}
      <button class="btn small danger solid" type="button" title="Stop recording (F8)" onclick={stopRecording}><Icon name="stop" size={14} /> Stop</button>
      <span class="live" role="status"><span class="dot pulse"></span> Recording. Use the application; every step appears here.</span>
      {#if recorder.held > 0}<span class="muted note">The check is added after what is being typed.</span>{/if}
    {:else if replaying}
      <button class="btn small danger" type="button" disabled={live.script.state === 'stopping'} onclick={() => attempt(() => api.control('stop'))}><Icon name="stop" size={14} /> Stop</button>
      <span class="live" role="status"><span class="dot going pulse"></span> Replaying{placeOf(result?.step ?? null) ? `, step ${placeOf(result?.step ?? null)} of ${events.length}` : '…'}</span>
    {:else}
      <button class="btn small" type="button" disabled={!live.connected || !idle} title="Record what you do in the application (F8)" onclick={() => record()}><span class="red"><Icon name="record" size={14} /></span> Record</button>
      {#if events.length > 0}
        <button class="btn small quiet" type="button" disabled={!live.connected || !idle} title="Record more steps at the end" onclick={() => record(true)}>Continue</button>
      {/if}
      <span class="gap"></span>
      <button class="btn small" type="button" disabled={events.length === 0 || !live.connected || !idle} title="Run the recording against the application (Shift+F8)" onclick={replay}><Icon name="play" size={14} /> Replay</button>
    {/if}
    <span class="gap"></span>
    {#if !recording}
      <button class="icon-btn" type="button" aria-label={recorder.undo ? `Undo: ${recorder.undo}` : 'Undo'} title="{recorder.undo ? `Undo: ${recorder.undo}` : 'Nothing to undo'} (Ctrl+Z)" disabled={!recorder.undo || !idle} onclick={undo}><Icon name="undo" /></button>
      <button class="icon-btn" type="button" aria-label={recorder.redo ? `Redo: ${recorder.redo}` : 'Redo'} title="{recorder.redo ? `Redo: ${recorder.redo}` : 'Nothing to do again'} (Ctrl+Shift+Z)" disabled={!recorder.redo || !idle} onclick={redo}><Icon name="redo" /></button>
    {/if}
    <button class="btn small quiet" type="button" aria-expanded={commenting} title="Put a comment into the recording{chosen ? `, after the selected ${chosen > 1 ? 'steps' : 'step'}` : ''}" onclick={() => (commenting = !commenting)}><Icon name="review" size={14} /> Comment</button>
    <button class="btn small quiet" type="button" title="Have the script take a picture of the window here" onclick={() => add({ action: 'screenshot', args: { title: 'Screenshot' } })}><Icon name="camera" size={14} /> Screenshot</button>
    <span class="grow"></span>
    {#if recorder.saved}<span class="muted note ellipsis" title="Saved as {recorder.saved}">Saved as {recorder.saved}</span>{/if}
    {#if !recording && !replaying && events.length > 0}
      {#if openTest}
        <button class="btn small quiet" type="button" title="Put the steps into {openTest}: at the cursor, or at the end of main" onclick={insert}>Insert into {openTest}</button>
      {/if}
      <button class="btn small quiet" type="button" onclick={discardRecording}><Icon name="trash" size={14} /> Discard</button>
      <button class="btn small primary" type="button" onclick={save}><Icon name="save" size={14} /> Save as test…</button>
    {/if}
  </div>
  {#if commenting}
    <form
      class="comment"
      onsubmit={(event) => {
        event.preventDefault()
        void comment()
      }}
    >
      <input class="input compact" type="text" aria-label="Comment" placeholder="What the next steps are about" bind:value={text} use:focus onkeydown={(event) => event.key === 'Escape' && (commenting = false)} />
      <button class="btn small" type="submit">Add</button>
    </form>
  {/if}
  {#if recorder.problem}<p class="banner error" role="alert">{recorder.problem}{events.length > 0 ? ' The steps up to then are kept.' : ''}</p>{/if}
  {#if recorder.truncated && !recorder.problem}<p class="banner warning">The application stopped telling about steps before the recording ended, so the last ones may be missing.</p>{/if}
  {#if result && told}<ReplayResult {result} onshow={(seq) => list?.show(seq)} ondismiss={() => (dismissed = true)} />{/if}

  {#if events.length === 0}
    <EmptyState icon="record" title={recording ? 'Waiting for the first step' : 'No recording'}>
      {#if recording}
        <p>Click, type and choose in the application.</p>
      {:else if live.connected}
        <p>Record what you do in the application, put checks between the steps, and save it all as a test.</p>
      {:else}
        <p>Connect to an application first.</p>
      {/if}
    </EmptyState>
  {:else}
    <div class="panel-body split">
      <Split name="recording" sized="second" initial={520} min={240} rest={320} label="Width of the script">
        {#snippet first()}
          <StepList bind:this={list} fixed={recording} failed={failedSteps} current={replaying ? (result?.step ?? null) : null} />
        {/snippet}
        {#snippet second()}<CodeView text={script} label="The recording's script" />{/snippet}
      </Split>
    </div>
    <p class="foot muted">
      {plural(events.length, 'step')}.
      {chosen > 1 ? `${chosen} are selected. What is added comes after the last of them.` : chosen ? 'Checks, comments and screenshots are added after the selected step.' : recording ? '' : 'Select a step to add something after it.'}
    </p>
  {/if}
</section>

<style>
  .gap {
    width: var(--space-2);
  }
  .red {
    display: inline-flex;
    color: var(--tone-bad-fg);
  }
  .live {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    font-size: var(--text-s);
  }
  .live .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--tone-bad-fg);
  }
  .live .dot.going {
    background: var(--tone-running-fg);
  }
  .note {
    font-size: var(--text-s);
  }
  .comment {
    display: flex;
    gap: var(--space-2);
    padding: var(--space-2) var(--space-3);
    border-bottom: 1px solid var(--border);
  }
  .banner {
    margin: var(--space-2) var(--space-3);
    padding: var(--space-2) var(--space-3);
    font-size: var(--text-s);
  }
  .split {
    display: flex;
    overflow: hidden;
  }
  .foot {
    flex: none;
    padding: 3px var(--space-3);
    border-top: 1px solid var(--border);
    font-size: var(--text-xs);
  }
</style>
