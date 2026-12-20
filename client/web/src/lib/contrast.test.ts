// Every text colour of the palette stays readable on the surfaces it is used on, in both themes (WCAG 2 contrast).
import { describe, expect, it } from 'vitest'
import css from '../styles/tokens.css?raw'

type Rule = { context: string[]; selector: string; decls: Map<string, string> }

/** The innermost rules of a style sheet (declarations only), each with the at-rules around it. */
function parseRules(source: string): Rule[] {
  const text = source.replace(/\/\*[\s\S]*?\*\//g, '')
  const rules: Rule[] = []
  const stack: string[] = []
  let buffer = ''
  for (const char of text) {
    if (char === '{') {
      stack.push(buffer.trim())
      buffer = ''
    } else if (char === '}') {
      const selector = stack.pop() ?? ''
      const decls = new Map<string, string>()
      for (const part of buffer.split(';')) {
        const colon = part.indexOf(':')
        if (colon > 0) decls.set(part.slice(0, colon).trim(), part.slice(colon + 1).trim())
      }
      if (decls.size > 0) rules.push({ context: [...stack], selector, decls })
      buffer = ''
    } else {
      buffer += char
    }
  }
  return rules
}

const rules = parseRules(css)
const findRule = (test: (rule: Rule) => boolean, what: string): Map<string, string> => {
  const found = rules.filter(test)
  if (found.length !== 1) throw new Error(`expected one ${what} block in tokens.css, found ${found.length}`)
  return found[0].decls
}
const theme = (name: string) => new RegExp(`\\[data-theme=['"]?${name}['"]?\\]`)

const shared = findRule((r) => r.context.length === 0 && r.selector === ':root', 'shared :root')
const dark = findRule((r) => r.context.length === 0 && r.selector.includes(':root') && theme('dark').test(r.selector), 'dark')
const light = findRule((r) => r.context.length === 0 && theme('light').test(r.selector), 'light')
const autoLight = findRule(
  (r) => r.context.some((c) => /prefers-color-scheme:\s*light/.test(c)) && theme('auto').test(r.selector),
  'auto (light)',
)

/** A token's value, following `var(--other)` within the theme. */
function resolve(tokens: Map<string, string>, name: string): string {
  const value = tokens.get(name) ?? shared.get(name)
  if (value === undefined) throw new Error(`${name} is not defined`)
  const alias = /^var\((--[\w-]+)\)$/.exec(value)
  return alias ? resolve(tokens, alias[1]) : value
}

function rgb(hex: string): [number, number, number] {
  let h = hex.replace('#', '')
  if (h.length === 3 || h.length === 4) h = [...h].map((c) => c + c).join('')
  if (!/^[0-9a-f]{6}([0-9a-f]{2})?$/i.test(h)) throw new Error(`${hex} is not a hex colour`)
  if (h.length === 8 && h.slice(6) !== 'ff') throw new Error(`${hex} is translucent: a text pair needs solid colours`)
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16)) as [number, number, number]
}

function luminance(hex: string): number {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

const TONES = ['attention', 'running', 'waiting', 'paused', 'done', 'bad']
const TEXT_SURFACES = [
  '--bg',
  '--surface',
  '--surface-2',
  '--surface-3',
  '--sidebar-bg',
  '--disabled-bg',
  '--input-bg',
  '--hover-bg',
  '--selected-bg',
]

/** [foreground, background, minimum] pairs that must hold in each theme. */
function pairs(): [string, string, number][] {
  const list: [string, string, number][] = []
  for (const fg of ['--text', '--text-muted']) for (const bg of TEXT_SURFACES) list.push([fg, bg, 4.5])
  for (const tone of TONES) {
    list.push([`--tone-${tone}-fg`, `--tone-${tone}-bg`, 4.5])
    for (const bg of ['--bg', '--surface']) list.push([`--tone-${tone}-fg`, bg, 4.5])
    list.push(['--text', `--tone-${tone}-bg`, 4.5]) // banners
  }
  list.push(['--text', '--accent-soft', 4.5])
  for (const bg of ['--bg', '--surface', '--accent-soft']) list.push(['--accent', bg, 4.5])
  list.push(['--text', '--surface-inset', 4.5])
  for (const part of ['keyword', 'string', 'number', 'comment', 'function']) list.push([`--code-${part}`, '--input-bg', 4.5])
  list.push(['--text', '--code-selection', 4.5])
  // Rows in the list of files and in the debugger, also under the pointer and chosen; what was found in a line.
  for (const bg of ['--hover-bg', '--accent-soft'])
    for (const fg of ['--tone-waiting-fg', '--tone-attention-fg', '--text-muted']) list.push([fg, bg, 4.5])
  for (const bg of ['--surface', '--hover-bg']) list.push(['--code-function', bg, 4.5])
  // Controls: their border must stand out from what is around them (WCAG non-text contrast).
  for (const bg of ['--bg', '--surface']) list.push(['--input-border', bg, 3])
  return list
}

describe('contrast', () => {
  it('uses the WCAG formula', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 5)
    expect(contrast('#777777', '#ffffff')).toBeCloseTo(4.48, 2)
  })
})

describe.each([
  ['dark', dark],
  ['light', light],
])('Graphite %s', (_name, tokens) => {
  it.each(pairs())('%s on %s has contrast of at least %d', (fg, bg, minimum) => {
    expect(contrast(resolve(tokens, fg), resolve(tokens, bg))).toBeGreaterThanOrEqual(minimum)
  })

  it.each(['--accent-btn', '--accent-btn-hover'])('keeps button text readable on both stops of %s', (gradient) => {
    const stops = resolve(tokens, gradient).match(/#[0-9a-f]{3,8}\b/gi) ?? []
    expect(stops).toHaveLength(2)
    for (const stop of stops) expect(contrast(resolve(tokens, '--on-accent'), stop), stop).toBeGreaterThanOrEqual(4.5)
  })
})

describe('tokens.css', () => {
  it('gives every colour token a light and a dark value', () => {
    const names = (tokens: Map<string, string>) => [...tokens.keys()].filter((k) => k.startsWith('--')).sort()
    expect(names(light)).toEqual(names(dark))
  })

  it('keeps the automatic light theme the same as the light theme', () => {
    expect(Object.fromEntries(autoLight)).toEqual(Object.fromEntries(light))
  })

  it('keeps raw colours out of the shared tokens', () => {
    for (const [name, value] of shared) expect(value, name).not.toMatch(/#[0-9a-f]{3,8}\b|rgb\(/i)
  })
})
