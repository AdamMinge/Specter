<script lang="ts">
  // The settings of a suite: the application its tests are for, and how they are run.
  import * as api from '../../lib/api'
  import { live } from '../../lib/live.svelte'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'
  import ProgramFields, { formOf, noProgram, programOf } from '../ui/ProgramFields.svelte'

  const app = live.suite?.app ?? { ...noProgram, restart: true }
  let form = $state(formOf(app))
  let restart = $state(app.restart)
  const settings = live.suite?.settings ?? { timeout: 600, retries: 0, keep_runs: 50 }
  // A field that is empty has no number: then it stays as it was.
  let timeout = $state<number | null>(settings.timeout)
  let retries = $state<number | null>(settings.retries)
  let keepRuns = $state<number | null>(settings.keep_runs)
  let busy = $state(false)
  let problem = $state('')

  const connected = $derived(live.connection.app?.path)

  async function save() {
    busy = true
    problem = ''
    try {
      const program = { ...programOf(form), restart } // first: it may say that something is wrong
      const runs = { timeout: timeout ?? settings.timeout, retries: retries ?? settings.retries, keep_runs: keepRuns ?? settings.keep_runs }
      if (JSON.stringify(runs) !== JSON.stringify(settings)) await api.saveRunSettings(runs)
      await api.setSuiteApp(program)
      ui.dialog = null
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
</script>

<Dialog title="Settings of the suite" submit="Save" {busy} {problem} onsubmit={save} onclose={() => (ui.dialog = null)}>
  <ProgramFields bind:form hint="Runs of the suite start it. Without one, they use the application Specter is connected to. A relative path starts at the suite's folder." folderHint="A relative one starts at the suite's folder." />
  {#if connected && connected !== form.path}
    <button class="link" type="button" onclick={() => (form.path = connected)}>Use the connected application</button>
  {/if}
  <label class="choice"><input type="checkbox" bind:checked={restart} /> Start it anew for every test</label>
  <fieldset>
    <legend>Runs</legend>
    <label class="field">
      <span>Time for one test</span>
      <input class="input" type="number" min="0" step="any" bind:value={timeout} />
      <small>Seconds. 0: as long as it likes.</small>
    </label>
    <label class="field">
      <span>Try again</span>
      <input class="input" type="number" min="0" max="20" bind:value={retries} />
      <small>How often a test that failed is run again.</small>
    </label>
    <label class="field">
      <span>Runs to keep</span>
      <input class="input" type="number" min="0" bind:value={keepRuns} />
      <small>{keepRuns === 0 ? 'All of them are kept.' : 'Older results are deleted. 0: none are.'}</small>
    </label>
  </fieldset>
</Dialog>

<style>
  fieldset {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    align-items: start;
    gap: var(--space-4);
    margin: 0;
    padding: var(--space-4) 0 0;
    border: 0;
    border-top: 1px solid var(--border);
  }
  legend {
    float: left; /* or it sits on the line above */
    grid-column: 1 / -1;
    padding: 0;
    font-weight: 650;
  }
  .choice {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }
</style>
