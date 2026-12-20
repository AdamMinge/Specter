<script lang="ts">
  // Rows of texts to change, to take out and to add: what a check expects of a table.
  import Icon from '../icons/Icon.svelte'
  import VirtualList from './VirtualList.svelte'

  let { rows = $bindable(), columns = [], label }: { rows: string[][]; /** The texts of the header, as far as they are known. */ columns?: string[]; label: string } = $props()

  const ROW = 30
  const width = $derived(Math.max(1, columns.length, rows[0]?.length ?? 0))
  const nameOf = (column: number) => columns[column] || `Column ${column}`

  const set = (y: number, x: number, text: string) => (rows = rows.map((row, i) => (i === y ? row.map((cell, j) => (j === x ? text : cell)) : row)))
</script>

<div class="table" role="group" aria-label={label}>
  <div class="wide" style:--width={width}>
    {#if columns.length > 0}
      <div class="row head" aria-hidden="true">{#each { length: width }, x (x)}<span class="ellipsis" title={nameOf(x)}>{nameOf(x)}</span>{/each}<span class="tool"></span></div>
    {/if}
    <div class="body" style:height="{Math.min(6.5, Math.max(1, rows.length)) * ROW}px">
      <VirtualList items={rows.map((cells, y) => ({ cells, y }))} height={ROW} key={(row) => row.y}>
        {#snippet row({ cells, y }: { cells: string[]; y: number })}
          <div class="row">
            {#each cells as cell, x (x)}
              <input class="input compact" type="text" spellcheck="false" aria-label="Row {y}, {nameOf(x)}" value={cell} oninput={(event) => set(y, x, event.currentTarget.value)} />
            {/each}
            <button class="icon-btn tool" type="button" aria-label="Take out row {y}" title="Take out this row" onclick={() => (rows = rows.filter((_, i) => i !== y))}><Icon name="x" size={12} /></button>
          </div>
        {/snippet}
      </VirtualList>
    </div>
  </div>
  <button class="btn small quiet add" type="button" onclick={() => (rows = [...rows, Array.from({ length: width }, () => '')])}><Icon name="plus" size={14} /> Add a row</button>
</div>

<style>
  .table {
    display: grid;
    gap: var(--space-1);
    min-width: 0;
    padding: var(--space-1);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-s);
    overflow-x: auto;
  }
  .wide {
    min-width: calc(var(--width) * 6rem + 30px);
  }
  .body {
    display: flex;
  }
  .row {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    height: 30px;
    padding: 0 2px;
  }
  .row > * {
    flex: 1 1 0;
    min-width: 0;
  }
  .row > .tool {
    flex: 0 0 26px;
  }
  .head {
    height: 22px;
    color: var(--text-muted);
    font-size: var(--text-xs);
    font-weight: 650;
  }
  .head span {
    padding: 0 8px;
  }
  .add {
    justify-self: start;
  }
</style>
