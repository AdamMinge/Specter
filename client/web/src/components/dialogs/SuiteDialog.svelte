<script lang="ts">
  // Open a suite, or make one.
  import { changeSuite } from '../../lib/actions'
  import { live } from '../../lib/live.svelte'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'
  import PathField from '../ui/PathField.svelte'

  let path = $state('')
  let busy = $state(false)
  let problem = $state('')

  const recent = $derived((live.settings?.recent_suites ?? []).filter((p) => p !== live.suite?.path))

  async function open(folder: string, create: boolean) {
    busy = true
    problem = ''
    try {
      if (!(await changeSuite(folder, create))) return
      ui.dialog = ui.next // such as saving the recording, for which the suite was wanted
      ui.next = null
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
  function leave() {
    ui.dialog = ui.next = null
  }
</script>

<Dialog title="Open or create a suite" submit="Open" {busy} disabled={path.trim() === ''} {problem} onsubmit={() => open(path, true)} onclose={leave}>
  <PathField label="Folder" kind="folder" bind:value={path} autofocus hint="A folder that is not there is made. The files of one that is there stay as they are." />
  {#if recent.length > 0}
    <div class="field">
      <span>Opened before</span>
      <ul>
        {#each recent as folder (folder)}
          <li><button class="link ellipsis" type="button" title={folder} onclick={() => open(folder, false)}>{folder}</button></li>
        {/each}
      </ul>
    </div>
  {/if}
</Dialog>

<style>
  ul {
    display: grid;
    gap: var(--space-1);
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: var(--text-s);
  }
  li {
    min-width: 0;
  }
  .link {
    display: block;
    max-width: 100%;
  }
</style>
