<script lang="ts">
  // A search in all files of the suite, in the place of their list. Every line that is found leads to the editor.
  import { files } from '../lib/files.svelte'
  import { plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { type FoundIn, parts, search, searchAll } from '../lib/search.svelte'
  import { messageOf } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'

  const WAIT_MS = 200
  let field = $state<HTMLInputElement>()
  let pane = $state<HTMLElement>()
  let found = $state.raw<{ wanted: string; files: FoundIn[]; more: boolean } | null>(null)
  let problem = $state('')

  $effect(() => {
    void search.asked
    field?.focus()
    field?.select()
  })
  const wanted = $derived(search.text.trim() === '' ? '' : search.text)
  const unsaved = $derived(files.unsaved())
  $effect(() => {
    void live.suite // a file has changed
    const [text, texts] = [wanted, unsaved]
    if (!text) {
      found = null
      return
    }
    let current = true
    const timer = setTimeout(() => {
      searchAll(text, texts).then(
        (answer) => {
          if (current) found = { wanted: text, files: answer.found, more: answer.more }
          problem = ''
        },
        (error) => current && (problem = messageOf(error)),
      )
    }, WAIT_MS)
    return () => {
      current = false
      clearTimeout(timer)
    }
  })
  const count = $derived(found?.files.reduce((sum, { places }) => sum + places.length, 0) ?? 0)

  function onkeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') search.open = false
    else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const all = [...(pane?.querySelectorAll<HTMLElement>('input, .place') ?? [])]
      const next = all.indexOf(document.activeElement as HTMLElement) + (event.key === 'ArrowDown' ? 1 : -1)
      all[next]?.focus()
    } else return
    event.preventDefault()
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions (the arrows go through what is in it) -->
<div class="panel" role="search" aria-label="Search in all files" bind:this={pane} {onkeydown}>
  <div class="panel-bar">
    <input class="input compact" type="search" aria-label="Text to find in all files" placeholder="Find in all files" spellcheck="false" autocomplete="off" bind:this={field} bind:value={search.text} />
    <button class="icon-btn" type="button" aria-label="Back to the files" title="Back to the files (Escape)" onclick={() => (search.open = false)}><Icon name="x" /></button>
  </div>
  <p class="said muted" role="status">
    {#if problem}{problem}
    {:else if !found}Type what to look for, in any capitals.
    {:else if count === 0}Nothing has “{found.wanted}”.
    {:else}{found.more ? 'The first ' : ''}{plural(count, 'line')} in {plural(found.files.length, 'file')}{/if}
  </p>
  <div class="panel-body">
    {#each found?.files ?? [] as { file, places } (file)}
      <h3 class="ellipsis" title={file}>{file} <span class="muted">{places.length}</span></h3>
      <ul>
        {#each places as place (place.line)}
          {@const [before, match, after] = parts(place, found!.wanted)}
          <li>
            <button class="place mono" type="button" title="{file}:{place.line}" onclick={() => files.open(file, place.line, { word: { column: place.column, length: [...found!.wanted].length } })}>
              <span class="number">{place.line}</span><span class="ellipsis">{before.length > 24 ? `…${before.slice(-16)}` : before}<mark>{match}</mark>{after}</span>
            </button>
          </li>
        {/each}
      </ul>
    {/each}
  </div>
</div>

<style>
  .panel-bar {
    gap: var(--space-1);
    padding-right: var(--space-1);
  }
  .said {
    flex: none;
    padding: var(--space-1) var(--space-3);
    font-size: var(--text-xs);
    overflow-wrap: anywhere;
  }
  h3 {
    padding: var(--space-1) var(--space-3);
    font-size: var(--text-s);
    font-weight: 600;
  }
  h3 .muted {
    font-weight: 400;
  }
  ul {
    margin: 0 0 var(--space-2);
    padding: 0;
    list-style: none;
  }
  .place {
    display: flex;
    gap: var(--space-2);
    width: 100%;
    padding: 2px var(--space-2) 2px var(--space-3);
    border: 0;
    background: none;
    color: var(--text);
    font-size: var(--text-xs);
    text-align: left;
    white-space: pre;
    cursor: pointer;
  }
  .place:hover {
    background: var(--hover-bg);
  }
  .place:focus-visible {
    outline-offset: -2px;
  }
  .number {
    flex: none;
    min-width: 2.2em;
    color: var(--text-muted);
    text-align: right;
  }
  .place .ellipsis {
    white-space: pre;
  }
  mark {
    border-radius: 2px;
    background: var(--code-line);
    color: inherit;
    font-weight: 700;
  }
</style>
