<script lang="ts">
  // Text to read, in the editor's looks: the script a recording makes.
  import { Editor } from '../lib/editor'

  let { text, label }: { text: string; label: string } = $props()

  let host: HTMLElement
  let editor = $state.raw<Editor>()

  $effect(() => {
    // svelte-ignore state_referenced_locally
    const made = new Editor(host, { label, readOnly: true })
    editor = made
    return () => made.destroy()
  })
  $effect(() => editor?.show('text', text))
</script>

<div class="host" bind:this={host}></div>

<style>
  .host {
    width: 100%;
    height: 100%;
    min-width: 0;
    overflow: hidden;
  }
</style>
