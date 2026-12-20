<script lang="ts">
  // Letting AI assistants work in this window, and how one is connected.
  import { onMount } from 'svelte'
  import * as api from '../../lib/api'
  import { copyText } from '../../lib/clipboard'
  import { live } from '../../lib/live.svelte'
  import { modal } from '../../lib/modal'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Icon from '../icons/Icon.svelte'

  let setup = $state.raw<{ claude: string; json: string } | null>(null)
  let problem = $state('')
  let busy = $state(false)
  let copied = $state('')

  const close = () => (ui.dialog = null)
  onMount(() => {
    api.assistantSetup().then((answer) => (setup = answer), (error) => (problem = messageOf(error)))
  })

  async function allow(event: Event) {
    const box = event.currentTarget as HTMLInputElement
    busy = true
    problem = ''
    try {
      await api.allowAssistants(box.checked)
    } catch (error) {
      problem = messageOf(error)
      box.checked = live.assistant.enabled
    } finally {
      busy = false
    }
  }
  function copy(what: string, text: string) {
    if (copyText(text)) copied = what
    else problem = 'This page may not copy. Select the text and copy it.'
  }
</script>

{#snippet code(title: string, hint: string, text: string)}
  <div class="way">
    <div class="head">
      <strong>{title}</strong>
      <button class="btn small" type="button" aria-label="Copy: {title}" onclick={() => copy(title, text)}><Icon name={copied === title ? 'check' : 'copy'} size={14} /> {copied === title ? 'Copied' : 'Copy'}</button>
    </div>
    <pre>{text}</pre>
    <small class="muted">{hint}</small>
  </div>
{/snippet}

<div class="modal-backdrop">
  <div class="card" role="dialog" aria-modal="true" aria-labelledby="assistant-title" use:modal={{ oncancel: close }}>
    <h2 id="assistant-title">AI assistants</h2>
    <p>
      An assistant that speaks MCP, such as Claude, can do what you do here: start the application, look at it, use it,
      check it, and write and run tests.
    </p>
    <label class="switch">
      <input type="checkbox" checked={live.assistant.enabled} disabled={busy} onchange={allow} data-autofocus />
      <span>
        <strong>Let assistants work in this window</strong>
        <small class="muted">
          They use the application and the suite that are open here, and you see what they do in the Console. When this is
          off, an assistant works by itself, with an application it starts.
        </small>
      </span>
    </label>
    {#if live.assistant.names.length > 0}<p class="here" role="status"><Icon name="assistant" size={14} /> Here now: {live.assistant.names.join(', ')}</p>{/if}
    {#if setup}
      {@render code('Claude Code', 'Run this once in a terminal.', setup.claude)}
      {@render code('Another program', 'Most programs take this entry in their file of MCP servers.', setup.json)}
    {/if}
    <p class="muted note">An assistant can run Python with your rights, as your tests do. Connect only one you trust.</p>
    {#if problem}<p class="banner error" role="alert">{problem}</p>{/if}
    <div class="actions"><button class="btn primary" type="button" onclick={close}>Close</button></div>
  </div>
</div>

<style>
  .card {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    width: min(40rem, calc(100vw - 2rem));
    max-height: calc(100vh - 2rem);
    padding: var(--space-6);
    overflow: auto;
  }
  .switch {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: var(--space-2);
    align-items: start;
    cursor: pointer;
  }
  .switch span {
    display: grid;
    gap: 2px;
  }
  small,
  .note {
    font-size: var(--text-s);
  }
  .here {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    color: var(--accent);
  }
  .way {
    display: grid;
    gap: var(--space-1);
  }
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  pre {
    max-height: 12rem;
    margin: 0;
    padding: var(--space-2) var(--space-3);
    border: 1px solid var(--border);
    border-radius: var(--radius-s);
    background: var(--surface-2);
    font-size: var(--text-s);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    overflow: auto;
    user-select: text;
  }
  .actions {
    display: flex;
    justify-content: flex-end;
  }
</style>
