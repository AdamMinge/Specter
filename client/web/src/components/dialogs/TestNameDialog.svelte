<script lang="ts">
  // Another name for a test, or the name of a second one like it.
  import { files } from '../../lib/files.svelte'
  import { isTestName, testName } from '../../lib/testName'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'
  import TestNameField from '../ui/TestNameField.svelte'

  let { test, copy, onclose }: { test: string; copy: boolean; onclose: () => void } = $props()

  // svelte-ignore state_referenced_locally
  const before = test.replace(/^test_/, '')
  // svelte-ignore state_referenced_locally
  let name = $state(copy ? `${before}_2` : before)
  let busy = $state(false)
  let problem = $state('')

  const wanted = $derived(testName(name))

  async function save() {
    busy = true
    problem = ''
    try {
      if (copy) await files.open(`${await files.copy(test, wanted)}.py`)
      else await files.rename(test, wanted)
      onclose()
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
</script>

<Dialog title={copy ? `Duplicate ${test}` : `Rename ${test}`} submit={copy ? 'Duplicate' : 'Rename'} {busy} disabled={!isTestName(name) || wanted === test} {problem} onsubmit={save} {onclose}>
  <TestNameField bind:name>
    {#snippet children(wanted)}
      {#if copy}{wanted}.py, with the text as it is in the editor{files.isDirty(`${test}.py`) ? ', also what is not saved' : ''}.
      {:else}{wanted}.py. Earlier results keep the old name.{/if}
    {/snippet}
  </TestNameField>
</Dialog>
