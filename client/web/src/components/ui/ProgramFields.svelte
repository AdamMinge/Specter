<script module lang="ts">
  import type { Program } from '../../lib/types'
  import { asLines, fromLines } from '../../lib/variables'

  export const noProgram: Program = { path: '', args: '', subprocess: '', folder: '', environment: {}, start_timeout: 30, close_timeout: 5 }

  /** A program while it is being edited: its variables are the text one types, and a field without a number is null. */
  export type ProgramForm = Omit<Program, 'environment' | 'start_timeout' | 'close_timeout'> & {
    variables: string
    start_timeout: number | null
    close_timeout: number | null
  }

  export function formOf({ path, args, subprocess, folder, environment, start_timeout, close_timeout }: Program): ProgramForm {
    return { path, args, subprocess, folder, variables: asLines(environment), start_timeout, close_timeout }
  }
  /** What is in the form; throws for what cannot be meant. */
  export function programOf({ variables, ...form }: ProgramForm): Program {
    const { variables: environment, wrong } = fromLines(variables)
    if (wrong) throw new Error(`"${wrong}" is no variable. Write one in each line, as NAME=value.`)
    return {
      path: form.path.trim(), args: form.args, subprocess: form.subprocess.trim(), folder: form.folder.trim(), environment,
      start_timeout: form.start_timeout ?? noProgram.start_timeout, close_timeout: form.close_timeout ?? noProgram.close_timeout,
    }
  }
</script>

<script lang="ts">
  // How an application is started. What few applications need is folded away, unless something is set there.
  import PathField from './PathField.svelte'

  let { form = $bindable(), hint = '', folderHint = '' }: { form: ProgramForm; hint?: string; folderHint?: string } = $props()

  const more =
    !!(form.subprocess || form.folder || form.variables) ||
    form.start_timeout !== noProgram.start_timeout ||
    form.close_timeout !== noProgram.close_timeout
</script>

<PathField label="Application" kind="app" bind:value={form.path} autofocus {hint} />
<label class="field"><span>Arguments</span><input class="input mono" type="text" spellcheck="false" bind:value={form.args} /></label>
<details open={more}>
  <summary>Folder, variables, launcher, times</summary>
  <div class="more">
    <PathField label="Runs in the folder" kind="folder" bind:value={form.folder} placeholder="The one the application is in" hint={folderHint} />
    <label class="field">
      <span>Environment variables</span>
      <textarea class="input mono" rows="3" spellcheck="false" placeholder={'NAME=value'} bind:value={form.variables}></textarea>
      <small>One in each line. They are added to yours; <code>{'${NAME}'}</code> stands for the value of one of yours, as in <code>{'PATH=/opt/qt/bin:${PATH}'}</code>.</small>
    </label>
    <label class="field">
      <span>Child process</span>
      <input class="input mono" type="text" spellcheck="false" bind:value={form.subprocess} />
      <small>Only for an application that is started by a launcher: the name of the process to attach to.</small>
    </label>
    <div class="times">
      <label class="field">
        <span>Time to start</span>
        <input class="input" type="number" min="0" step="any" placeholder={String(noProgram.start_timeout)} bind:value={form.start_timeout} />
        <small>Seconds until it can be tested.</small>
      </label>
      <label class="field">
        <span>Time to quit</span>
        <input class="input" type="number" min="0" step="any" placeholder={String(noProgram.close_timeout)} bind:value={form.close_timeout} />
        <small>Seconds. After that Specter ends it.</small>
      </label>
    </div>
  </div>
</details>

<style>
  summary {
    width: fit-content;
    color: var(--text-muted);
    font-size: var(--text-s);
    cursor: pointer;
  }
  summary:hover {
    color: var(--text);
  }
  .more {
    display: grid;
    gap: var(--space-4);
    padding-top: var(--space-3);
  }
  .times {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-4);
  }
  textarea {
    resize: vertical;
  }
</style>
