// The pictures of `checkPicture`: taking what a run saw as right.
import { SvelteSet } from 'svelte/reactivity'
import { runTests } from './actions'
import * as api from './api'
import { attempt, type PictureCheck, ui } from './ui.svelte'

const taken = new SvelteSet<string>()
const keyOf = ({ run, test, entry }: PictureCheck) => `${run}/${test}/${entry}`

/** The picture of this check is what the suite compares with now. */
export const isTaken = (check: PictureCheck) => taken.has(keyOf(check))

/** What the button says that leads to it. */
export const takeWords = (check: PictureCheck) => (check.expected ? 'Take the new picture…' : 'Take this picture…')

/** Make what the check saw the picture to compare with, after a question: it replaces a file of the suite. */
export async function takePicture(check: PictureCheck): Promise<void> {
  const file = `pictures/${check.name}.png`
  const yes = await ui.ask({
    title: check.expected ? `Take the new picture “${check.name}”?` : `Take this picture as “${check.name}”?`,
    message: check.expected
      ? `It replaces ${file} of the suite. From then on checkPicture expects what this run saw.`
      : `It becomes ${file} of the suite, which checkPicture then expects. One that was made since is replaced.`,
    confirm: check.expected ? 'Replace it' : 'Take it',
  })
  if (!yes || !(await attempt(() => api.acceptPicture(check.run, check.test, check.entry)))) return
  taken.add(keyOf(check))
  ui.picture = null
  ui.say(`${file} is the picture to compare with now. Run the test again to see it pass.`, 'done', { label: 'Run it again', run: () => void runTests([check.test]) })
}
