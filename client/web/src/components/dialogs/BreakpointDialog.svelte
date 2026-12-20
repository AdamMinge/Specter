<script lang="ts">
  // When a breakpoint stops.
  import Dialog from '../ui/Dialog.svelte'

  let { place, condition, onset, onclose }: { place: string; condition: string; onset: (condition: string) => void; onclose: () => void } = $props()

  // svelte-ignore state_referenced_locally
  let wanted = $state(condition)
</script>

<Dialog
  title="Breakpoint at {place}"
  submit="Set"
  onsubmit={() => {
    onset(wanted)
    onclose()
  }}
  {onclose}
>
  <label class="field">
    <span>Stop only when</span>
    <input class="input mono" type="text" spellcheck="false" autocomplete="off" placeholder="row == 3" bind:value={wanted} data-autofocus />
    <small>An expression with the variables there. Empty: stop every time.</small>
  </label>
</Dialog>
