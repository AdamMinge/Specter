<script lang="ts">
  // How an object is found: its query in parts, and what it finds now. A failure leads here to have its object fixed, and
  // the object map to change a query.
  import { tick, untrack } from 'svelte'
  import { pick } from '../../lib/actions'
  import * as api from '../../lib/api'
  import { copyText } from '../../lib/clipboard'
  import { files } from '../../lib/files.svelte'
  import { plural } from '../../lib/format'
  import { live } from '../../lib/live.svelte'
  import { nameChanges } from '../../lib/nameChanges.svelte'
  import { inWords, type Part, partsOf, proposal, queryOf, sameQuery, typeOf, wordFor } from '../../lib/query'
  import { selection } from '../../lib/selection.svelte'
  import type { Selected, Shown } from '../../lib/types'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Icon from '../icons/Icon.svelte'
  import Dialog from '../ui/Dialog.svelte'
  import FoundPicture from './FoundPicture.svelte'
  import QueryParts from './QueryParts.svelte'

  let { query: old, symbol: given, again }: { query: string; symbol?: string; again?: () => void } = $props()

  const LOOK_MS = 250
  /** A failure brought one here; else the query is changed because somebody wants it so. */
  const failed = $derived(given === undefined)

  // svelte-ignore state_referenced_locally
  let parts = $state<Part[]>(partsOf(old) ?? [])
  /** What was typed as a query, while it is not one. */
  let raw = $state<string | null>(null)
  // svelte-ignore state_referenced_locally
  let symbol = $state(given ?? '')
  // svelte-ignore state_referenced_locally
  let searched = $state(given !== undefined)
  let shown = $state.raw<Shown | null>(null)
  let looking = $state(false)
  let wrong = $state('')
  let busy = $state(false)
  let problem = $state('')

  const query = $derived(raw ?? queryOf(parts))
  const same = $derived(sameQuery(query, old))
  const empty = $derived(raw === null && !parts.some((part) => part.on))
  const canLook = $derived(live.connected && !live.busy)

  // The name of the query; a script can also have one of its own, that is in no object map.
  $effect(() => {
    if (searched) return
    api.names().then(
      (names) => {
        symbol = names.find((entry) => sameQuery(entry.query, old))?.symbol ?? ''
        searched = true
      },
      () => (searched = true),
    )
  })

  // What it finds, a moment after the last change of it. What the application does meanwhile counts too.
  let asked = 0
  $effect(() => {
    void live.treeVersion
    const wanted = query
    if (!canLook || empty || raw !== null) {
      shown = null
      return
    }
    const timer = setTimeout(() => void look(wanted), untrack(() => shown) ? LOOK_MS : 0)
    return () => clearTimeout(timer)
  })
  async function look(wanted: string) {
    const turn = ++asked
    looking = true
    try {
      const found = await api.look(wanted)
      if (turn !== asked) return
      shown = found
      wrong = ''
    } catch (error) {
      if (turn !== asked) return
      shown = null
      wrong = messageOf(error)
    } finally {
      if (turn === asked) looking = false
    }
  }

  // An object is chosen, in the application or in the picture: it is the one to be found from now on.
  // svelte-ignore state_referenced_locally
  let before = selection.id
  $effect(() => {
    const object = selection.detail
    if (!object || object.id === before) return
    before = object.id
    untrack(() => take(object))
  })
  function take(object: Selected) {
    raw = null
    problem = ''
    parts = proposal(object.exact, object.query)
  }
  async function choose(id: string) {
    if (id === selection.id && selection.detail) take(selection.detail)
    else await selection.select(id)
  }

  function typed(text: string) {
    const made = partsOf(text)
    raw = made ? null : text
    if (made) parts = made
  }
  function leaveOut(name: string) {
    parts = parts.map((part) => (part.name === name ? { ...part, on: false } : part))
  }
  const count = $derived(shown?.count ?? null)
  /** What stands in the way, when it is one condition: the one that leaves the fewest to choose from. */
  const hint = $derived(shown?.without.filter((one) => one.count > 0).toSorted((a, b) => a.count - b.count)[0])
  const says = $derived(
    !live.connected
      ? 'Connect to the application to see what this finds.'
      : live.busy
        ? 'Something uses the application now. What this finds is shown when it has ended.'
        : raw !== null
          ? 'This is not a query yet.'
          : empty
            ? 'Switch on what the object is known by.'
            : wrong || (count === null ? 'Looking…' : count === 0 ? 'Finds nothing in the application as it is now.' : count === 1 ? 'Finds exactly one object.' : `Finds ${plural(count, 'object')}. A test needs exactly one.`),
  )

  async function save(thenAgain = false) {
    if (!symbol) {
      if (copyText(query)) ui.say('The query is copied.', 'done')
      close()
      return
    }
    const [kind, other] = [typeOf(old), typeOf(query)]
    if (kind && other && kind !== other) {
      const yes = await ui.ask({
        title: `Use another kind of object for ${symbol}?`,
        message: `${symbol} is a ${kind}, and this finds a ${other}. The tests that use ${symbol} may do something else then.`,
        confirm: 'Use it',
      })
      if (!yes) return
    }
    busy = true
    problem = ''
    try {
      if (!(await files.saveAll())) return
      const done = await nameChanges.query(symbol, old, query)
      const next = again // taken now: what a dialog was given is gone once it is closed
      ui.say(`${symbol} is found by its new query.`, 'done', { label: 'Undo', run: () => void nameChanges.undo(done) })
      close()
      if (thenAgain) next?.()
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
  async function close() {
    if (live.marking) await pick() // it would go on without anybody to choose for
    await tick()
    ui.repair = null
  }
</script>

<Dialog
  title={symbol ? (failed ? `Fix ${symbol}` : `How ${symbol} is found`) : failed ? 'Fix this object' : 'A query'}
  submit={!searched || symbol ? 'Save' : 'Copy the query'}
  also={again && symbol ? { label: 'Save and run again', disabled: live.busy, run: () => save(true) } : undefined}
  broad
  {busy}
  disabled={!searched || empty || raw !== null || (symbol !== '' && same)}
  {problem}
  onsubmit={() => save()}
  onclose={close}
>
  {#if failed}
    <p>The test looked for <strong>{inWords(old)}</strong> and did not find exactly one. Point at the object it means, or change what it is known by.</p>
  {/if}
  <div class="halves">
    <div class="how">
      <div class="choose">
        <button class="btn small" class:primary={failed} type="button" disabled={!canLook} aria-pressed={live.marking} onclick={pick}><Icon name="target" size={14} /> {live.marking ? 'Point at it in the application…' : 'Pick it in the application'}</button>
        {#if selection.detail && !live.marking}
          {@const object = selection.detail}
          <button class="btn small quiet" type="button" title="It is selected in the tree" onclick={() => take(object)}>Use {object.name || object.type}</button>
        {/if}
      </div>
      <QueryParts bind:parts />
      <details>
        <summary>As text</summary>
        <textarea class="textarea mono" rows="4" spellcheck="false" aria-label="The query as text" value={query} oninput={(event) => typed(event.currentTarget.value)}></textarea>
      </details>
      {#if searched && !symbol}
        <p class="muted small">This query is not in the object map: it is written in the test itself. Copy the new one to put it there.</p>
      {/if}
    </div>
    <div class="what">
      <p class="says" class:good={count === 1} class:bad={count !== null && count !== 1 || wrong !== '' || raw !== null} role="status" aria-busy={looking}>
        <Icon name={count === 1 ? 'check' : count === null && !wrong ? 'search' : 'alert'} size={14} /> {says}
      </p>
      {#if hint}
        <p class="hint">Without <em>{wordFor(hint.part)}</em> it finds {hint.count === 1 ? 'one' : hint.count}. <button class="link" type="button" onclick={() => leaveOut(hint.part)}>Leave it out</button></p>
      {/if}
      {#if shown && shown.count > 0}<FoundPicture {shown} onchoose={choose} />{/if}
    </div>
  </div>
</Dialog>

<style>
  .halves {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: var(--space-4);
    /* as high as it gets with a picture, so that it does not jump */
    min-height: min(26rem, 55vh);
  }
  .how,
  .what {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    min-width: 0;
  }
  .choose {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }
  .says {
    display: flex;
    align-items: baseline;
    gap: 6px;
    font-weight: 600;
  }
  .says > :global(svg) {
    flex: none;
    align-self: center;
  }
  .good {
    color: var(--tone-done-fg);
  }
  .bad {
    color: var(--tone-bad-fg);
  }
  .small,
  .hint,
  summary {
    font-size: var(--text-s);
  }
  summary {
    color: var(--text-muted);
    cursor: pointer;
  }
  textarea {
    width: 100%;
    margin-top: var(--space-2);
    overflow-wrap: anywhere;
    resize: vertical;
  }
</style>
