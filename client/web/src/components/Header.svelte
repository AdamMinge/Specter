<script lang="ts">
  // The bar on top: the application, what one does with it, and the suite.
  import { changeSuite, disconnect, pick, record, runTests, stopRecording } from '../lib/actions'
  import * as api from '../lib/api'
  import { files } from '../lib/files.svelte'
  import { folderName, listed } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { results } from '../lib/results.svelte'
  import { attempt, ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import Menu, { type MenuItem } from './Menu.svelte'
  import RunMenu from './RunMenu.svelte'
  import ThemeToggle from './ThemeToggle.svelte'

  const connection = $derived(live.connection)
  const recording = $derived(live.recorder.state === 'recording')

  const appItems = $derived<MenuItem[]>([
    { label: 'Disconnect', icon: 'plug', detail: 'it keeps running', action: () => void disconnect(false) },
    { label: 'Close the application', icon: 'x', action: () => void disconnect(true) },
    { label: 'Connect to another…', icon: 'refresh', action: () => (ui.dialog = 'connect') },
  ])
  const suiteItems = $derived<MenuItem[]>([
    { label: 'Open or create…', icon: 'folder', disabled: live.testing || live.script.state !== 'idle', action: () => (ui.dialog = 'suite') },
    { label: 'Settings of the suite…', icon: 'settings', disabled: !live.suite, action: () => (ui.dialog = 'app') },
    { label: 'Show the folder', icon: 'folder', disabled: !live.suite, action: () => void attempt(api.openFolder) },
    {
      label: 'Close the suite',
      icon: 'x',
      disabled: !live.suite || live.testing || live.script.state !== 'idle',
      action: () => void attempt(() => changeSuite(null)),
    },
    ...files.away.map(({ suite, files: names }, i) => ({
      label: `Open ${folderName(suite)} again`,
      icon: 'edit' as const,
      detail: `${listed(names)} not saved`,
      group: i === 0 ? 'With unsaved text' : undefined,
      disabled: live.testing || live.script.state !== 'idle',
      action: () => void attempt(() => changeSuite(suite)),
    })),
  ])
</script>

<header>
  <span class="logo"><img src="/favicon.svg" alt="" width="22" height="22" /> Specter</span>

  {#if connection.state === 'connected' && connection.app}
    <Menu label="Application: {connection.app.name}, {connection.app.elsewhere ? `at ${connection.app.host}:${connection.app.port}` : `process ${connection.app.pid}`}" items={appItems}>
      <span class="dot on"></span><span class="ellipsis">{connection.app.name}</span>
    </Menu>
  {:else if connection.state === 'connecting'}
    <span class="going ellipsis" role="status" title={connection.message}><span class="dot pulse"></span> {connection.message || 'Connecting…'}</span>
    <button class="btn small" type="button" title="End the start; an application that was started for it is closed" onclick={() => disconnect(false)}>Cancel</button>
  {:else}
    <button class="btn small primary" type="button" onclick={() => (ui.dialog = 'connect')}><Icon name="plug" size={14} /> Connect…</button>
  {/if}

  <span class="line"></span>
  {#if recording}
    <button class="btn small danger solid" type="button" title="Stop recording (F8)" onclick={stopRecording}><Icon name="stop" size={14} /> Stop recording</button>
  {:else}
    <button class="btn small" type="button" disabled={!live.connected || live.busy} title="Record what you do in the application (F8)" onclick={() => record()}><span class="red"><Icon name="record" size={14} /></span> Record</button>
  {/if}
  <button class="btn small" type="button" aria-pressed={live.marking} class:pressed={live.marking} disabled={!live.connected} title="Point at an object in the application, and rest the pointer on it to select it (F6)" onclick={pick}><Icon name="target" size={14} /> {live.marking ? 'Picking…' : 'Pick'}</button>

  <span class="grow"></span>
  {#if live.link === 'down'}<span class="badge attention" role="status"><Icon name="refresh" size={12} /> Reconnecting…</span>{/if}

  {#if live.assistant.names.length > 0}
    <button class="btn small quiet assistant" type="button" aria-label="AI assistants here: {live.assistant.names.join(', ')}" title={live.assistant.last ? `${live.assistant.names.join(', ')}: ${live.assistant.last.text}` : live.assistant.names.join(', ')} onclick={() => (ui.dialog = 'assistant')}>
      <Icon name="assistant" size={14} /><span class="ellipsis">{live.assistant.last?.text ?? live.assistant.names.join(', ')}</span>
    </button>
  {/if}
  <Menu label={live.suite ? `Suite: ${live.suite.path}` : 'Suite'} items={suiteItems} align="right">
    <Icon name="folder" size={14} /><span class="ellipsis">{live.suite?.name ?? 'No suite'}</span>
  </Menu>
  {#if live.testing}
    <button class="btn small danger" type="button" disabled={live.run?.state === 'stopping'} onclick={() => attempt(api.stopTests)}><Icon name="stop" size={14} /> Stop tests</button>
  {:else}
    <button class="btn small" type="button" disabled={!live.suite || live.suite.tests.length === 0 || live.busy} title="Run every test of the suite in a fresh application" onclick={() => runTests(null)}><Icon name="play" size={14} /> Run tests</button>
    {#if live.suite}<RunMenu failed={results.failed} />{/if}
  {/if}
  <span class="line"></span>
  <button class="icon-btn" type="button" aria-label="AI assistants" title="AI assistants" onclick={() => (ui.dialog = 'assistant')}><Icon name="assistant" /></button>
  <button class="icon-btn" type="button" aria-label="Keys" title="Keys (?)" onclick={() => (ui.dialog = 'keys')}><Icon name="keyboard" /></button>
  <button class="icon-btn" type="button" aria-label="Settings" title="Settings" onclick={() => (ui.dialog = 'settings')}><Icon name="settings" /></button>
  <ThemeToggle />
</header>

<style>
  header {
    position: relative;
    z-index: 3;
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-2);
    min-height: 46px;
    padding: var(--space-1) var(--space-3);
    border-bottom: 1px solid var(--border);
    background: var(--sidebar-bg);
  }
  .logo {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    margin-right: var(--space-2);
    font-weight: 650;
    letter-spacing: -0.01em;
  }
  .grow {
    flex: 1;
  }
  .line {
    flex: none;
    width: 1px;
    height: 20px;
    margin: 0 var(--space-1);
    background: var(--border-strong);
  }
  .dot {
    flex: none;
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }
  .dot.on {
    background: var(--tone-done-fg);
  }
  .going {
    max-width: 22rem;
    color: var(--text-muted);
    font-size: var(--text-s);
  }
  .going .dot {
    display: inline-block;
    margin-right: var(--space-1);
    background: var(--tone-running-fg);
  }
  .red {
    display: inline-flex;
    color: var(--tone-bad-fg);
  }
  .btn:disabled .red {
    color: inherit;
  }
  .assistant {
    max-width: 20rem;
    color: var(--accent);
  }
  .pressed {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
</style>
