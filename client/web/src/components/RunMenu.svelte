<script lang="ts">
  // The arrow beside a "Run": which tests, and how. What is chosen under "How" stays on, and shows as icons in it.
  import { runTests } from '../lib/actions'
  import { plural } from '../lib/format'
  import { live } from '../lib/live.svelte'
  import { runChoices, times } from '../lib/runChoices.svelte'
  import { testsByTag, withTags } from '../lib/tags'
  import { ui } from '../lib/ui.svelte'
  import Icon from './icons/Icon.svelte'
  import Menu, { type MenuItem } from './Menu.svelte'

  /** `failed`: those of the run one looks at, or of the last one. */
  let { failed }: { failed: string[] } = $props()

  const TAGS = 5 // one click away; the others are in the dialog

  const suite = $derived(live.suite)
  const tags = $derived(testsByTag(suite?.infos ?? {}))
  const again = $derived(failed.filter((test) => suite?.tests.includes(test)))
  const usual = $derived(suite?.settings.retries ?? 0)
  const items = $derived<MenuItem[]>([
    { label: 'All tests', icon: 'play', detail: plural(suite?.tests.length ?? 0, 'test'), disabled: live.busy || !suite?.tests.length, action: () => void runTests(null) },
    { label: 'The failed ones again', icon: 'refresh', detail: again.length > 0 ? plural(again.length, 'test') : 'none failed', disabled: live.busy || again.length === 0, action: () => void runTests(again) },
    ...tags.slice(0, TAGS).map(([tag], i) => ({
      label: tag, group: i === 0 ? 'Only those with the tag' : undefined, detail: plural(withTags(suite?.infos ?? {}, [tag]).length, 'test'), disabled: live.busy,
      action: () => void runTests(null, { tags: [tag] }),
    })),
    tags.length > 0
      ? { label: 'Choose tags…', disabled: live.busy, action: () => (ui.dialog = 'tags') }
      : { label: 'By tag', detail: 'a test gets one with TAGS = ["smoke"]', disabled: true, action: () => {} },
    { label: 'A picture for every step', group: 'How', detail: 'slower', checked: runChoices.trace, action: () => (runChoices.trace = !runChoices.trace) },
    { label: 'Renew the pictures', detail: 'of checkPicture, once', checked: runChoices.renew, action: () => (runChoices.renew = !runChoices.renew) },
    ...[null, 0, 1, 2, 3].map((count, i) => ({
      label: count === null ? 'As the suite says' : times(count)[0].toUpperCase() + times(count).slice(1), detail: count === null ? times(usual) : undefined,
      group: i === 0 ? 'Try failed tests again' : undefined, radio: true, checked: runChoices.retries === count, action: () => (runChoices.retries = count),
    })),
  ])
  const on = $derived(runChoices.on)
</script>

<Menu label={on.length > 0 ? `Which tests to run, and how. On: ${on.map((choice) => choice.text).join(', ')}` : 'Which tests to run, and how'} {items} align="right">
  {#if on.length > 0}<span class="on">{#each on as choice (choice.icon)}<Icon name={choice.icon} size={14} />{/each}</span>{/if}
</Menu>

<style>
  .on {
    display: inline-flex;
    gap: var(--space-1);
    color: var(--accent);
  }
</style>
