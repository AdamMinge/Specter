<script lang="ts">
  // One workspace: the application's objects above (tree, picture, properties), the tests of it below.
  import { onMount, tick, untrack } from 'svelte'
  import { check, pick, record, redo, replay, runFresh, runTest, stopRecording, undo } from './lib/actions'
  import * as api from './lib/api'
  import { reportUnsaved } from './lib/closing.svelte'
  import { copyText } from './lib/clipboard'
  import { enterPanel, findObject, keepFocus } from './lib/focus'
  import { files } from './lib/files.svelte'
  import { listed } from './lib/format'
  import { isTyping } from './lib/keys'
  import { connect, live } from './lib/live.svelte'
  import { nameChanges } from './lib/nameChanges.svelte'
  import { keepResults, results } from './lib/results.svelte'
  import { search } from './lib/search.svelte'
  import type { Control } from './lib/types'
  import { attempt, type Panel, ui } from './lib/ui.svelte'
  import ConfirmDialog from './components/ConfirmDialog.svelte'
  import ConsolePanel from './components/ConsolePanel.svelte'
  import AssistantDialog from './components/dialogs/AssistantDialog.svelte'
  import CheckDialog from './components/dialogs/CheckDialog.svelte'
  import ConnectDialog from './components/dialogs/ConnectDialog.svelte'
  import DifferenceDialog from './components/dialogs/DifferenceDialog.svelte'
  import KeysDialog from './components/dialogs/KeysDialog.svelte'
  import NameDialog from './components/dialogs/NameDialog.svelte'
  import PictureCheckDialog from './components/dialogs/PictureCheckDialog.svelte'
  import PictureDialog from './components/dialogs/PictureDialog.svelte'
  import QueryDialog from './components/dialogs/QueryDialog.svelte'
  import SettingsDialog from './components/dialogs/SettingsDialog.svelte'
  import StepDialog from './components/dialogs/StepDialog.svelte'
  import SuiteAppDialog from './components/dialogs/SuiteAppDialog.svelte'
  import SuiteDialog from './components/dialogs/SuiteDialog.svelte'
  import TagsDialog from './components/dialogs/TagsDialog.svelte'
  import Header from './components/Header.svelte'
  import Icon from './components/icons/Icon.svelte'
  import NamesPanel from './components/NamesPanel.svelte'
  import ObjectTree from './components/ObjectTree.svelte'
  import PreviewPanel from './components/PreviewPanel.svelte'
  import PropertyPanel from './components/PropertyPanel.svelte'
  import RecorderPanel from './components/RecorderPanel.svelte'
  import Timeline from './components/results/Timeline.svelte'
  import ResultsPanel from './components/ResultsPanel.svelte'
  import TestsPanel from './components/TestsPanel.svelte'
  import Toasts from './components/Toasts.svelte'
  import Guard from './components/ui/Guard.svelte'
  import Split from './components/ui/Split.svelte'
  import Tabs from './components/ui/Tabs.svelte'

  reportUnsaved()
  keepResults()
  onMount(() => {
    api.about().then(
      (about) => {
        ui.dialogs = about.dialogs
        ui.version = about.version
        ui.fake = about.fake
      },
      () => {},
    )
    return connect()
  })

  const tabs = $derived<{ id: Panel; label: string; count?: number }[]>([
    { id: 'recorder', label: 'Recorder', count: live.recorder.count || undefined },
    { id: 'tests', label: 'Tests', count: live.suite?.tests.length },
    { id: 'results', label: 'Results', count: results.failed.length || undefined },
    { id: 'names', label: 'Object map' },
    { id: 'console', label: 'Console' },
  ])
  const PANELS = { recorder: RecorderPanel, tests: TestsPanel, results: ResultsPanel, names: NamesPanel, console: ConsolePanel }

  /** A dialog that cannot be shown must not stay in the way of the window. */
  function closeAll(error: unknown, reset: () => void) {
    console.error(error)
    ui.conflict?.answer(null)
    ui.dialog = ui.timeline = ui.repair = ui.picture = null
    ui.say(`This dialog cannot be shown: ${error instanceof Error ? error.message : String(error)}`, 'error')
    reset()
  }

  const ENDED = 'This window belongs to a Specter that has ended, and cannot connect any more. Open Specter again.'
  const unsaved = $derived(files.dirty.length > 0)
  function copyUnsaved() {
    const text = Object.entries(files.unsaved()).map(([name, those]) => `# ${name}\n${those}`).join('\n\n')
    if (copyText(text)) ui.say('The unsaved text is copied.', 'done')
  }

  // A lost application is told once, where the eye is; the header shows that there is none.
  let told = ''
  $effect(() => {
    const { state, message } = live.connection
    if (state === 'lost' && message !== told) ui.say(message, 'error')
    told = state === 'lost' ? message : ''
  })

  // Another panel is shown while the focus was in the one before: it goes along.
  let panels = $state<HTMLElement>()
  $effect.pre(() => {
    void ui.panel
    if (untrack(() => panels)?.querySelector('[role=tabpanel]:not([hidden])')?.contains(document.activeElement)) void follow()
  })
  async function follow() {
    await tick()
    if (document.activeElement?.closest('[hidden]')) (document.activeElement as HTMLElement).blur() // not every browser does that
    await keepFocus()
  }

  function goTo(panel: Panel) {
    ui.panel = panel
    void enterPanel()
  }

  // The keys; `lib/keys.ts` has the list of them for the user. Those of the editor, the tree and the steps are there.
  function onkeydown(event: KeyboardEvent) {
    if (event.key === 'F5') event.preventDefault() // also in a dialog: the page is not to be loaded again
    if (event.defaultPrevented && event.key !== 'F5') return
    if (ui.modal || !live.ready) return
    const { state } = live.script
    const control = (command: Control) => void attempt(() => api.control(command))
    const stepping = (command: Control) => state === 'paused' && control(command)
    // Only where the test is in view: it must not start from elsewhere, unseen.
    const test = ui.panel === 'tests' && files.current?.startsWith('test_') ? files.current.slice(0, -3) : null
    const ctrl = event.ctrlKey || event.metaKey
    const key = `${ctrl ? 'Ctrl+' : ''}${event.shiftKey ? 'Shift+' : ''}${event.key.length === 1 ? event.key.toLowerCase() : event.key}`
    const KEYS: Record<string, () => unknown> = {
      F5: () => (state === 'paused' ? control('resume') : test && !live.busy && runTest(test)),
      'Ctrl+F5': () => test && !live.busy && runFresh(test),
      'Shift+F5': () => state !== 'idle' && state !== 'stopping' && control('stop'),
      F6: () => live.connected && pick(),
      F7: () => live.connected && check(),
      F8: () => (live.recorder.state === 'recording' ? stopRecording() : live.connected && !live.busy && record()),
      'Shift+F8': replay,
      'Ctrl+Shift+f': () => live.suite && search.show(),
      'Ctrl+Shift+o': findObject,
      F10: () => stepping('next'),
      F11: () => stepping('step'),
      'Shift+F11': () => stepping('finish'),
    }
    const typing = isTyping(event.target)
    // By the place of the key: on some keyboards a digit needs Shift. With Alt it writes a sign.
    const panel = ctrl && !event.shiftKey && !event.altKey ? tabs[Number(/^Digit(\d)$/.exec(event.code)?.[1]) - 1] : undefined
    if (panel) goTo(panel.id)
    else if (!typing && event.key === '?') ui.dialog = 'keys'
    else if (!typing && ui.panel === 'recorder' && key === 'Ctrl+z') void undo()
    else if (!typing && ui.panel === 'recorder' && (key === 'Ctrl+Shift+z' || key === 'Ctrl+y')) void redo()
    else if (!typing && ui.panel === 'names' && key === 'Ctrl+z') void nameChanges.undo()
    else if (event.key === 'Escape' && live.marking) void pick()
    else if (!typing && event.key === 'Escape' && ui.toasts.length > 0) ui.dismiss(ui.toasts.at(-1)!.id)
    else if (KEYS[key]) KEYS[key]()
    else return
    event.preventDefault()
  }
</script>

<svelte:window {onkeydown} />

<div class="app">
  <Header />
  {#if live.link === 'ended' && live.ready}
    <p class="banner error ended" role="alert">
      <span>{ENDED} {unsaved ? `${listed(files.dirty)} ${files.dirty.length === 1 ? 'is' : 'are'} not saved: copy the text before you close this window.` : ''}</span>
      {#if unsaved}<button class="btn small" type="button" onclick={copyUnsaved}><Icon name="copy" size={14} /> Copy the unsaved text</button>{/if}
    </p>
  {/if}
  {#if live.ready}
    <main>
      <Split name="lower" direction="column" sized="second" share initial={0.45} min={140} rest={160} label="Height of the lower panels" only={ui.tall ? 'second' : null}>
        {#snippet first()}
          <Split name="objects" initial={340} min={200} rest={460} label="Width of the object tree">
            {#snippet first()}<Guard name="Objects"><ObjectTree /></Guard>{/snippet}
            {#snippet second()}
              <Split name="properties" sized="second" initial={400} min={260} rest={200} label="Width of the properties">
                {#snippet first()}<Guard name="Preview"><PreviewPanel /></Guard>{/snippet}
                {#snippet second()}<Guard name="Properties"><PropertyPanel /></Guard>{/snippet}
              </Split>
            {/snippet}
          </Split>
        {/snippet}
        {#snippet second()}
          <div class="lower" bind:this={panels}>
            <div class="tabs">
              <Tabs label="Panels" panel="panel" {tabs} active={ui.panel} onchange={(id) => (ui.panel = id as Panel)} />
              <button class="icon-btn tall" type="button" aria-pressed={ui.tall} aria-label="Use the whole window" title="Use the whole window for these panels" onclick={() => (ui.tall = !ui.tall)}><Icon name="expand" /></button>
            </div>
            <!-- All of them stay: an editor with its history, a place in a list. -->
            {#each tabs as { id, label } (id)}
              {@const Component = PANELS[id]}
              <div class="content" role="tabpanel" id={id === ui.panel ? 'panel' : undefined} aria-labelledby="panel-tab-{id}" hidden={id !== ui.panel}><Guard name={label}><Component /></Guard></div>
            {/each}
          </div>
        {/snippet}
      </Split>
    </main>
  {:else if live.link === 'down'}
    <p class="away muted" role="status">Specter's server does not answer. Trying again…</p>
  {:else if live.link === 'ended'}
    <p class="away muted" role="status">{ENDED}</p>
  {/if}
</div>

<svelte:boundary onerror={closeAll}>
  {#if ui.dialog === 'connect'}<ConnectDialog />
  {:else if ui.dialog === 'suite'}<SuiteDialog />
  {:else if ui.dialog === 'save'}<NameDialog recording />
  {:else if ui.dialog === 'newtest'}<NameDialog recording={false} />
  {:else if ui.dialog === 'app'}<SuiteAppDialog />
  {:else if ui.dialog === 'settings'}<SettingsDialog />
  {:else if ui.dialog === 'assistant'}<AssistantDialog />
  {:else if ui.dialog === 'tags'}<TagsDialog />
  {:else if ui.dialog === 'step'}<StepDialog />
  {:else if ui.dialog === 'check'}<CheckDialog />
  {:else if ui.dialog === 'checkpicture'}<PictureCheckDialog />
  {:else if ui.dialog === 'keys'}<KeysDialog />{/if}
  {#if ui.timeline}<Timeline {...ui.timeline} onclose={() => (ui.timeline = null)} />{/if}
  {#if ui.repair !== null}{#key ui.repair}<QueryDialog query={ui.repair} {...ui.repairFor} />{/key}{/if}
  {#if ui.conflict}{#key ui.conflict}<DifferenceDialog conflict={ui.conflict} />{/key}{/if}
  {#if ui.picture}<PictureDialog {...ui.picture} onclose={() => (ui.picture = null)} />{/if}
</svelte:boundary>
{#if ui.question}
  {@const question = ui.question}
  {#key question}
    <ConfirmDialog title={question.title} message={question.message} confirmLabel={question.confirm} cancelLabel={question.cancel} onconfirm={() => question.answer(true)} oncancel={() => question.answer(false)} />
  {/key}
{/if}
<Toasts />

<style>
  .app {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-width: 760px;
  }
  main {
    flex: 1;
    min-height: 0;
  }
  .ended {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-3);
    margin: var(--space-2) var(--space-3);
    padding: var(--space-2) var(--space-3);
    font-size: var(--text-s);
  }
  .lower {
    display: flex;
    flex-direction: column;
    width: 100%;
    min-width: 0;
    background: var(--sidebar-bg);
  }
  .tabs {
    position: relative;
    flex: none;
  }
  .tall {
    position: absolute;
    top: 5px;
    right: var(--space-2);
  }
  .content {
    flex: 1;
    min-height: 0;
  }
  .away {
    margin: auto;
  }
</style>
