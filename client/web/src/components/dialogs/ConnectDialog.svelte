<script lang="ts">
  // Start an application, attach to one that runs, or connect to one by the address of its server.
  import * as api from '../../lib/api'
  import { live } from '../../lib/live.svelte'
  import type { Process, Program } from '../../lib/types'
  import { attempt, messageOf, ui } from '../../lib/ui.svelte'
  import Icon from '../icons/Icon.svelte'
  import Dialog from '../ui/Dialog.svelte'
  import ProgramFields, { formOf, noProgram, programOf } from '../ui/ProgramFields.svelte'
  import Tabs from '../ui/Tabs.svelte'

  const settings = live.settings
  const suite = live.suite
  const last: Program = settings?.recent_apps[0] ?? noProgram

  let way = $state<'launch' | 'attach' | 'reach'>('launch')
  const before = settings?.reached ?? ''
  let host = $state(before.slice(0, before.lastIndexOf(':')) || '127.0.0.1')
  let port = $state<number | null>(Number(before.slice(before.lastIndexOf(':') + 1)) || settings?.port || null)
  let token = $state('')
  let form = $state(formOf(suite?.app_path ? { ...suite.app, path: suite.app_path, folder: suite.app_folder } : last))
  let processes = $state.raw<Process[] | null>(null) // null: not read yet
  let filter = $state('')
  let pid = $state<number | null>(null)
  let busy = $state(false)
  let cancelling = $state(false)
  let problem = $state('')
  let taken = $state(0) // the form opens what it folds away anew for another program

  const shown = $derived(
    (processes ?? []).filter((p) => `${p.name} ${p.pid} ${p.path}`.toLowerCase().includes(filter.trim().toLowerCase())).slice(0, 200),
  )
  /** The chosen process, as long as it is in the list: nobody attaches to one that they do not see. */
  const chosen = $derived(shown.find((p) => p.pid === pid))

  async function load() {
    try {
      processes = await api.processes()
    } catch (error) {
      processes ??= []
      problem = messageOf(error)
    }
  }
  function turn(to: string) {
    way = to as typeof way
    problem = ''
    if (way === 'attach') void load()
  }
  async function connect() {
    busy = true
    cancelling = false
    problem = ''
    try {
      if (way === 'launch') await api.launch(programOf(form))
      else if (way === 'attach') await api.attach(chosen!.pid)
      else await api.reach(host.trim(), port!, token)
      ui.dialog = null
    } catch (error) {
      if (!(error instanceof api.ApiError && error.code === 'cancelled')) problem = messageOf(error)
    } finally {
      busy = false
    }
  }
  async function cancel() {
    if (cancelling) return
    cancelling = true
    await attempt(() => api.disconnect(false))
  }
</script>

<Dialog
  title="Connect to an application"
  submit={cancelling && busy ? 'Cancelling…' : busy ? 'Connecting…' : way === 'launch' ? 'Start' : way === 'attach' ? 'Attach' : 'Connect'}
  {busy}
  disabled={way === 'launch' ? form.path.trim() === '' : way === 'attach' ? !chosen : host.trim() === '' || !port}
  {problem}
  wide
  onsubmit={connect}
  onclose={() => (ui.dialog = null)}
  oncancel={cancel}
>
  {#if settings && !settings.library_exists && !ui.fake && way !== 'reach'}
    <p class="banner warning">
      {settings.library_used ? `The Specter server library was not found: ${settings.library_used}.` : 'The Specter server library is not set.'}
      <button class="link" type="button" onclick={() => (ui.dialog = 'settings')}>Choose it in the settings</button>
    </p>
  {/if}
  <Tabs label="How to connect" panel="connect-panel" tabs={[{ id: 'launch', label: 'Start an application' }, { id: 'attach', label: 'Attach to a running one' }, { id: 'reach', label: 'By its address' }]} active={way} onchange={turn} />
  <div id="connect-panel" role="tabpanel" aria-labelledby="connect-panel-tab-{way}" class="way">
    {#if way === 'launch'}
      {#key taken}<ProgramFields bind:form />{/key}
      {#if settings && settings.recent_apps.length > 1}
        <div class="field">
          <span>Started before</span>
          <ul class="list">
            {#each settings.recent_apps as app (JSON.stringify(app))}
              <li><button type="button" class="ellipsis mono" title={`${app.path} ${app.args}`} onclick={() => ((form = formOf(app)), taken++)}>{app.path} {app.args}</button></li>
            {/each}
          </ul>
        </div>
      {/if}
    {:else if way === 'reach'}
      <p class="muted about">For an application that has the Specter server in it already: on another computer, on a device, or in a container.</p>
      <div class="address">
        <label class="field"><span>Computer</span><input class="input mono" type="text" spellcheck="false" bind:value={host} data-autofocus /></label>
        <label class="field"><span>Port</span><input class="input mono" type="number" min="1" max="65535" bind:value={port} /></label>
      </div>
      <label class="field">
        <span>Token</span>
        <input class="input mono" type="password" autocomplete="off" spellcheck="false" bind:value={token} />
        <small>Only for a server that asks for one: the <code>SPECTER_SERVER_TOKEN</code> of the application's environment. Specter does not keep it.</small>
      </label>
      <small class="muted">The server listens on this computer only, unless <code>SPECTER_SERVER_HOST</code> says something else in the application's environment. Whoever reaches its port can then use the application, so give it a token.</small>
    {:else}
      <div class="search">
        <input class="input" type="search" placeholder="Name, path or process id" aria-label="Find a process" bind:value={filter} data-autofocus />
        <button class="btn" type="button" onclick={load}><Icon name="refresh" size={14} /> Refresh</button>
      </div>
      <ul class="list processes" aria-label="Processes">
        {#each shown as process (process.pid)}
          <li>
            <label class:chosen={pid === process.pid}>
              <input class="visually-hidden" type="radio" name="process" value={process.pid} bind:group={pid} />
              <span class="name">{process.name}{#if process.qt} <span class="tag" title="It uses Qt, so it can be attached to">Qt</span>{/if}</span>
              <span class="pid">{process.pid}</span>
              <span class="path mono ellipsis" title={process.path}>{process.path}</span>
            </label>
          </li>
        {:else}
          <li class="none muted">{processes ? 'No process matches.' : 'Reading the processes…'}</li>
        {/each}
      </ul>
    {/if}
  </div>
</Dialog>

<style>
  .way {
    display: grid;
    gap: var(--space-4);
  }
  .banner {
    font-size: var(--text-s);
  }
  .about {
    margin: 0;
  }
  .address {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 8rem;
    gap: var(--space-3);
  }
  .search {
    display: flex;
    gap: var(--space-2);
  }
  .list {
    max-height: 9rem;
    margin: 0;
    padding: var(--space-1);
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--radius-s);
    background: var(--surface-inset);
    list-style: none;
    font-size: var(--text-s);
  }
  .processes {
    height: 18rem;
    max-height: 40vh;
  }
  .list button,
  .list label {
    width: 100%;
    padding: 3px 8px;
    border: 0;
    border-radius: 4px;
    background: none;
    color: var(--text);
    text-align: left;
    cursor: pointer;
  }
  .list label {
    display: grid;
    grid-template-columns: minmax(8rem, 1fr) 5rem minmax(0, 2fr);
    gap: var(--space-2);
  }
  .list button:hover,
  .list label:hover {
    background: var(--hover-bg);
  }
  .list label.chosen {
    background: var(--accent-soft);
  }
  .list label:focus-within {
    outline: 2px solid var(--accent);
  }
  .name {
    font-weight: 500;
    overflow-wrap: anywhere;
  }
  .name .tag {
    margin-left: var(--space-1);
    padding: 0 6px;
    text-transform: none;
  }
  .pid,
  .path {
    color: var(--text-muted);
    font-variant-numeric: tabular-nums;
  }
  .none {
    padding: 3px 8px;
  }
</style>
