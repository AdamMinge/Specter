<script lang="ts">
  // The name of a test: for the recording to save, or for a new empty one.
  import * as api from '../../lib/api'
  import { files } from '../../lib/files.svelte'
  import { live } from '../../lib/live.svelte'
  import { isTestName, testName } from '../../lib/testName'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'
  import TestNameField from '../ui/TestNameField.svelte'

  let { recording }: { recording: boolean } = $props()

  // svelte-ignore state_referenced_locally
  let name = $state(recording ? live.recorder.saved.replace(/^test_/, '') : '')
  let busy = $state(false)
  let problem = $state('')

  const test = $derived(testName(name))

  async function save() {
    busy = true
    problem = ''
    try {
      // `names.py` gets the new objects, and must not have changes that are only in the editor.
      if (recording && !(await files.save('names.py'))) return
      let answer: { test: string }
      if (recording) {
        try {
          answer = await api.saveRecording(test, false)
        } catch (error) {
          if (!(error instanceof api.ApiError) || error.code !== 'exists') throw error
          const yes = await ui.ask({
            title: `Replace ${test}?`,
            message: 'The suite has a test of this name. The recording replaces it.',
            confirm: 'Replace it',
          })
          if (!yes) return
          answer = await api.saveRecording(test, true)
        }
      } else answer = await api.addTest(test)
      ui.dialog = null
      ui.panel = 'tests'
      await files.load(`${answer.test}.py`, true) // what an editor has of a replaced test is out of date
      await files.open(`${answer.test}.py`)
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
</script>

<Dialog title={recording ? 'Save the recording as a test' : 'New test'} submit={recording ? 'Save' : 'Create'} {busy} disabled={!isTestName(name)} {problem} onsubmit={save} onclose={() => (ui.dialog = null)}>
  <TestNameField bind:name placeholder="login">
    {#snippet children(test)}{test}.py in {live.suite?.name ?? 'the suite'}{/snippet}
  </TestNameField>
</Dialog>
