// The icon set: line glyphs on a 24 × 24 grid, drawn with the current text colour (see Icon.svelte). Each icon is a
// list of paths; a path marked `fill` is filled instead of stroked (dots).

export type IconPath = { d: string; fill?: boolean }

export type IconName =
  | 'check'
  | 'dot'
  | 'pause'
  | 'play'
  | 'x'
  | 'alert'
  | 'file'
  | 'terminal'
  | 'test'
  | 'review'
  | 'chevron-right'
  | 'chevron-down'
  | 'search'
  | 'copy'
  | 'sun'
  | 'moon'
  | 'refresh'
  | 'settings'
  | 'contrast'
  | 'plus'
  | 'record'
  | 'stop'
  | 'target'
  | 'step-into'
  | 'step-over'
  | 'step-out'
  | 'folder'
  | 'camera'
  | 'trash'
  | 'plug'
  | 'window'
  | 'bug'
  | 'save'
  | 'edit'
  | 'expand'
  | 'checks'
  | 'info'
  | 'undo'
  | 'redo'
  | 'keyboard'
  | 'assistant'
  | 'timeline'
  | 'report'
  | 'more'

/** A circle as a path, so that every glyph is made of paths only. */
const circle = (cx: number, cy: number, r: number): string =>
  `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`

const FILE_OUTLINE = 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z'
const FILE_FOLD = 'M14 3v5h5'

export const ICONS: Record<IconName, readonly IconPath[]> = {
  check: [{ d: 'M20 6 9 17l-5-5' }],
  dot: [{ d: circle(12, 12, 4), fill: true }],
  pause: [{ d: 'M9 5v14' }, { d: 'M15 5v14' }],
  play: [{ d: 'M7 4.5v15l12-7.5z' }],
  x: [{ d: 'M6 6l12 12' }, { d: 'M18 6 6 18' }],
  alert: [{ d: 'M10.3 4.2 2.6 17.5A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0z' }, { d: 'M12 9.5v4' }, { d: 'M12 17h.01' }],
  file: [{ d: FILE_OUTLINE }, { d: FILE_FOLD }],
  terminal: [{ d: 'M4 17l6-5-6-5' }, { d: 'M12 19h8' }],
  test: [
    { d: 'M9 3h6' },
    { d: 'M10 3v6.5L4.6 18.4A1.7 1.7 0 0 0 6 21h12a1.7 1.7 0 0 0 1.4-2.6L14 9.5V3' },
    { d: 'M7.5 15h9' },
  ],
  review: [{ d: 'M21 15a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z' }, { d: 'M8 9h8' }, { d: 'M8 13h5' }],
  'chevron-right': [{ d: 'M9 6l6 6-6 6' }],
  'chevron-down': [{ d: 'M6 9l6 6 6-6' }],
  search: [{ d: circle(11, 11, 7) }, { d: 'M20 20l-4-4' }],
  copy: [
    { d: 'M10 9h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1V10a1 1 0 0 1 1-1z' },
    { d: 'M6 15H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v1' },
  ],
  sun: [
    { d: circle(12, 12, 4) },
    { d: 'M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4' },
  ],
  moon: [{ d: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z' }],
  refresh: [{ d: 'M20 11a8 8 0 0 0-14.6-4.5' }, { d: 'M4 3v4h4' }, { d: 'M4 13a8 8 0 0 0 14.6 4.5' }, { d: 'M20 21v-4h-4' }],
  settings: [
    { d: 'M4 7h9' },
    { d: 'M17 7h3' },
    { d: circle(15, 7, 2) },
    { d: 'M4 17h3' },
    { d: 'M11 17h9' },
    { d: circle(9, 17, 2) },
  ],
  contrast: [{ d: circle(12, 12, 9) }, { d: 'M12 3a9 9 0 0 1 0 18z', fill: true }],
  plus: [{ d: 'M12 5v14' }, { d: 'M5 12h14' }],
  'record': [{ d: circle(12, 12, 6), fill: true }],
  'stop': [{ d: 'M7 7h10v10H7z', fill: true }],
  'target': [{ d: circle(12, 12, 7) }, { d: 'M12 2v5M12 17v5M2 12h5M17 12h5' }],
  'step-into': [{ d: 'M12 3v10' }, { d: 'M8 9l4 4 4-4' }, { d: circle(12, 19, 1.6), fill: true }],
  'step-over': [{ d: 'M4 13a8 8 0 0 1 15-3' }, { d: 'M20 5v5h-5' }, { d: circle(12, 18, 1.6), fill: true }],
  'step-out': [{ d: 'M12 13V3' }, { d: 'M8 7l4-4 4 4' }, { d: circle(12, 19, 1.6), fill: true }],
  'folder': [{ d: 'M3 6a1 1 0 0 1 1-1h5l2 2.500h9a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z' }],
  'camera': [{ d: 'M4 8h3.500L9 5.500h6L16.5 8H20a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z' }, { d: circle(12, 13, 3.2) }],
  'trash': [{ d: 'M4 7h16' }, { d: 'M9 7V4h6v3' }, { d: 'M6 7l1 13h10l1-13' }],
  'plug': [{ d: 'M9 3v5M15 3v5' }, { d: 'M6 8h12v3a6 6 0 0 1-12 0z' }, { d: 'M12 17v4' }],
  'window': [{ d: 'M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z' }, { d: 'M3 9.500h18' }],
  'bug': [{ d: 'M8 10a4 4 0 0 1 8 0v5a4 4 0 0 1-8 0z' }, { d: 'M9.5 6.5 8 4.500M14.5 6.5 16 4.500M8 11H4M20 11h-4M8 15.500H4.500M19.5 15.500H16M12 10v9' }],
  'save': [{ d: 'M5 4h11l3 3v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1z' }, { d: 'M8 4v5h7V4' }, { d: 'M8 20v-6h8v6' }],
  'edit': [{ d: 'M4 20l1-4L16 5l3 3L8 19z' }, { d: 'M13.5 7.500l3 3' }],
  'expand': [{ d: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5' }],
  'info': [{ d: circle(12, 12, 9) }, { d: 'M12 11v5.5' }, { d: 'M12 7.5h.01' }],
  'undo': [{ d: 'M8 5 4 9l4 4' }, { d: 'M4 9h10a5.5 5.5 0 0 1 0 11h-3' }],
  'redo': [{ d: 'M16 5l4 4-4 4' }, { d: 'M20 9H10a5.5 5.5 0 0 0 0 11h3' }],
  'keyboard': [{ d: 'M4 6h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1z' }, { d: 'M7 10h.01M10.3 10h.01M13.700 10h.01M17 10h.01M8 14h8' }],
  'assistant': [{ d: 'M11 4c.8 4.600 2.400 6.200 7 7-4.600.8-6.200 2.400-7 7-.8-4.600-2.400-6.200-7-7 4.600-.8 6.200-2.400 7-7z' }, { d: 'M18.500 15.500v5M16 18h5' }],
  'timeline': [{ d: 'M3 6h18M3 18h18' }, { d: 'M7 6v12M12 6v12M17 6v12' }],
  'report': [{ d: FILE_OUTLINE }, { d: FILE_FOLD }, { d: 'M9 13h6M9 17h4' }],
  'more': [{ d: circle(5, 12, 1.6), fill: true }, { d: circle(12, 12, 1.6), fill: true }, { d: circle(19, 12, 1.6), fill: true }],
  'checks': [{ d: 'M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z' }, { d: 'M8 12l3 3 5-6' }],
}

export const ICON_NAMES = Object.keys(ICONS) as IconName[]
