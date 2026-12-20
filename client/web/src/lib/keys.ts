// The keys, as the list of them shows them. What they do is where it belongs: App, the editor, the panels.

export interface Keys {
  keys: string[]
  does: string
}

export const KEYS: { where: string; keys: Keys[] }[] = [
  {
    where: 'Everywhere',
    keys: [
      { keys: ['F8'], does: 'Record, or stop recording' },
      { keys: ['Shift+F8'], does: 'Replay the recording' },
      { keys: ['F6'], does: 'Pick an object in the application' },
      { keys: ['F7'], does: 'Put a check of the selected object, or of the property one is at, into the recording' },
      { keys: ['Ctrl+1', 'Ctrl+5'], does: 'Go to the lower panels: Recorder, Tests, Results, Object map, Console' },
      { keys: ['Ctrl+Shift+O'], does: 'Find an object in the tree' },
      { keys: ['Escape'], does: 'Leave a dialog, stop picking, or dismiss a message' },
      { keys: ['?'], does: 'Show this list' },
    ],
  },
  {
    where: 'Lists with buttons in their rows',
    keys: [
      { keys: ['↑', '↓'], does: 'Go from row to row: properties, files, results, object map' },
      { keys: ['←', '→'], does: 'Go through the buttons of a row' },
      { keys: ['↓'], does: 'From the filter to the first row' },
    ],
  },
  {
    where: 'Tests',
    keys: [
      { keys: ['F5'], does: 'Run the test in the open application' },
      { keys: ['Ctrl+F5'], does: 'Run the test in a fresh application' },
      { keys: ['Ctrl+S'], does: 'Save the file' },
      { keys: ['F9'], does: 'Set or remove a breakpoint' },
      { keys: ['Shift+F9'], does: 'Say when the breakpoint stops' },
      { keys: ['F4', 'Shift+F4'], does: 'Go to the next warning, or the one before' },
      { keys: ['Ctrl+.'], does: 'Write what the warning proposes' },
      { keys: ['Ctrl+Space'], does: 'Complete what comes after “names.” and “m.”' },
      { keys: ['Ctrl+F'], does: 'Find in the file' },
      { keys: ['Ctrl+Shift+F'], does: 'Find in all files' },
      { keys: ['F2', 'Delete'], does: 'Rename or delete the test one is at in the list' },
    ],
  },
  {
    where: 'While a script is paused',
    keys: [
      { keys: ['F5'], does: 'Go on' },
      { keys: ['F10'], does: 'Step over' },
      { keys: ['F11'], does: 'Step into' },
      { keys: ['Shift+F11'], does: 'Step out' },
      { keys: ['Shift+F5'], does: 'Stop the script, also while it runs' },
    ],
  },
  {
    where: 'Recorder',
    keys: [
      { keys: ['↑', '↓'], does: 'Choose a step; with Shift several, with Ctrl+A all' },
      { keys: ['Enter'], does: 'Change the step' },
      { keys: ['Alt+↑', 'Alt+↓'], does: 'Move the chosen steps' },
      { keys: ['F2'], does: 'Rename the object of the step' },
      { keys: ['Delete'], does: 'Remove the chosen steps' },
      { keys: ['Ctrl+Z'], does: 'Undo' },
      { keys: ['Ctrl+Shift+Z'], does: 'Do it again' },
    ],
  },
  {
    where: 'Object map',
    keys: [{ keys: ['Ctrl+Z'], does: 'Take back the last change of a name or a query' }],
  },
  {
    where: 'Timeline of a test',
    keys: [
      { keys: ['↑', '↓'], does: 'Choose a step' },
      { keys: ['←', '→'], does: 'Before and after the step' },
    ],
  },
  {
    where: 'Objects',
    keys: [
      { keys: ['↓', 'Enter'], does: 'From the filter to the first match' },
      { keys: ['→', '←'], does: 'Open and close an object' },
      { keys: ['F7'], does: 'Among the entries of a table: check the cell one is at' },
    ],
  },
]

/** Whether a key belongs to what one types in. */
export function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable || target.closest('.cm-editor')) return true
  return target.matches('textarea, select, input:not([type=checkbox], [type=radio], [type=button])')
}
