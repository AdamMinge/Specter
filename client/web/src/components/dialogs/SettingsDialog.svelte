<script lang="ts">
  import * as api from '../../lib/api'
  import { live } from '../../lib/live.svelte'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'
  import PathField from '../ui/PathField.svelte'

  const settings = live.settings
  let library = $state(settings?.library ?? '')
  let host = $state(settings?.host ?? '127.0.0.1')
  let port = $state<number | null>(settings?.port ?? 5010)
  let busy = $state(false)
  let problem = $state('')

  const hint = $derived.by(() => {
    if (library || !settings?.library_used) return 'specter.dll on Windows, libspecter.so on Linux: the part that is put into the application.'
    const from = settings.library_source === 'environment' ? 'from the environment' : 'found beside Specter'
    return `Empty: ${settings.library_used} is used (${from}).`
  })

  async function save() {
    busy = true
    problem = ''
    try {
      await api.saveSettings({ library: library.trim(), host: host.trim(), port: port ?? 0 })
      ui.dialog = null
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
</script>

<Dialog title="Settings" submit="Save" {busy} {problem} onsubmit={save} onclose={() => (ui.dialog = null)}>
  <PathField label="Specter server library" kind="library" bind:value={library} {hint} autofocus />
  <div class="address">
    <label class="field"><span>Host</span><input class="input mono" type="text" spellcheck="false" bind:value={host} /></label>
    <label class="field"><span>Port</span><input class="input mono" type="number" min="1" max="65535" bind:value={port} /></label>
  </div>
  <p class="muted note">Where the server in the application listens. A started application gets another port by itself when this one is in use.</p>
  {#if ui.version}<p class="muted note">Specter {ui.version}</p>{/if}
</Dialog>

<style>
  .address {
    display: grid;
    grid-template-columns: 1fr 8rem;
    gap: var(--space-3);
  }
  .note {
    font-size: var(--text-s);
  }
</style>
