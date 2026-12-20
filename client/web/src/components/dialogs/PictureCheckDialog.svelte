<script lang="ts">
  // A check of how the selected object looks. The picture of now is kept in the suite, under a name.
  import { insert } from '../../lib/actions'
  import * as api from '../../lib/api'
  import { live } from '../../lib/live.svelte'
  import { selection } from '../../lib/selection.svelte'
  import { messageOf, ui } from '../../lib/ui.svelte'
  import Dialog from '../ui/Dialog.svelte'

  const object = selection.detail
  let name = $state(object?.name || object?.type || '')
  let percent = $state('0')
  let busy = $state(false)
  let problem = $state('')

  const tolerance = $derived(percent.trim() === '' ? 0 : Number(percent.replace(',', '.')))
  const wrong = $derived(!(tolerance >= 0 && tolerance <= 100))
  const close = () => (ui.dialog = null)

  $effect(() => {
    if (!object) close()
  })

  // What the preview shows: the object alone, or its window with the place of the object in it.
  const HEIGHT = 160
  const WIDTH = 440
  const look = $derived.by(() => {
    const preview = live.preview
    if (!object || !preview || preview.object !== object.id || preview.empty) return null
    const area = preview.frame ?? { x: 0, y: 0, width: preview.width, height: preview.height }
    if (area.width <= 0 || area.height <= 0) return null
    const scale = Math.min(1, WIDTH / area.width, HEIGHT / area.height)
    return { url: api.previewUrl(preview.seq), area, scale, whole: preview.width }
  })

  async function add() {
    if (!object) return
    busy = true
    problem = ''
    const check = (overwrite: boolean) =>
      insert({ action: 'checkPicture', args: { name: name.trim(), tolerance: Number((tolerance / 100).toFixed(8)), overwrite } }, object.id)
    try {
      try {
        await check(false)
      } catch (error) {
        if (!(error instanceof api.ApiError) || error.code !== 'exists') throw error
        const yes = await ui.ask({
          title: `Replace the picture “${name.trim()}”?`,
          message: 'The suite has a picture of this name. Every test that compares with it gets the new one.',
          confirm: 'Replace it',
        })
        if (!yes) return
        await check(true)
      }
      close()
      ui.say(`The recording checks that it looks like “${name.trim()}”.`, 'done')
    } catch (error) {
      problem = messageOf(error)
    } finally {
      busy = false
    }
  }
</script>

{#if object}
  <Dialog title="Check how {object.name || object.type} looks" submit="Add the check" {busy} disabled={name.trim() === '' || wrong} {problem} onsubmit={add} onclose={close}>
    {#if look}
      <div class="look" role="img" aria-label="{object.name || object.type} as it looks now" style:width="{look.area.width * look.scale}px" style:height="{look.area.height * look.scale}px">
        <img src={look.url} alt="" style:width="{look.whole * look.scale}px" style:left="{-look.area.x * look.scale}px" style:top="{-look.area.y * look.scale}px" />
      </div>
    {/if}
    <label class="field">
      <span>Name of the picture</span>
      <input class="input" type="text" spellcheck="false" autocomplete="off" bind:value={name} data-autofocus />
      <small>{name.trim() ? `pictures/${name.trim()}.png in ${live.suite?.name ?? 'the suite'}` : 'The test finds the picture by it.'}</small>
    </label>
    <label class="field">
      <span>May differ, in % of the picture</span>
      <input class="input short" type="text" inputmode="decimal" autocomplete="off" bind:value={percent} aria-invalid={wrong ? 'true' : undefined} />
      <small class:wrong>{wrong ? 'This has to be a number from 0 to 100.' : '0: every pixel has to be the same. 1 allows for one in a hundred.'}</small>
    </label>
  </Dialog>
{/if}

<style>
  .look {
    position: relative;
    justify-self: center;
    overflow: hidden;
    border-radius: 2px;
    box-shadow: 0 0 0 1px var(--border-strong);
  }
  .look img {
    position: absolute;
    max-width: none;
  }
  .short {
    width: 6rem;
  }
  .field small.wrong {
    color: var(--tone-bad-fg);
  }
</style>
