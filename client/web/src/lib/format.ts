// How values and times are written.
import type { IconName } from '../components/icons/icons'
import type { Json, Outcome, Tone } from './types'

const round = (value: number) => Math.round(value * 1000) / 1000

/** A property's value as one line of text. */
export function show(value: Json): string {
  if (value === null) return ''
  if (typeof value === 'string') return value
  if (typeof value === 'number') return String(round(value))
  if (typeof value === 'boolean') return value ? 'true' : 'false'
  if (Array.isArray(value)) return `[${value.map(show).join(', ')}]`
  const { type, ...parts } = value
  const { x, y, width, height } = parts
  if (type === 'QRect' || type === 'QRectF') return `${show(x)}, ${show(y)}, ${show(width)} × ${show(height)}`
  if (type === 'QSize' || type === 'QSizeF') return `${show(width)} × ${show(height)}`
  if (type === 'QPoint' || type === 'QPointF') return `${show(x)}, ${show(y)}`
  const text = Object.entries(parts)
    .map(([name, part]) => `${name}: ${show(part)}`)
    .join(', ')
  return typeof type === 'string' ? `${type}(${text})` : `{${text}}`
}

/** The parts of Qt's positions and sizes, in the order `show` writes them. */
const PARTS: Record<string, string[]> = {
  QRect: ['x', 'y', 'width', 'height'],
  QSize: ['width', 'height'],
  QPoint: ['x', 'y'],
}
function partsOf(value: Json): string[] | null {
  if (value === null || typeof value !== 'object' || Array.isArray(value) || typeof value.type !== 'string') return null
  const parts = PARTS[value.type.replace(/F$/, '')]
  return parts?.every((part) => typeof value[part] === 'number') ? parts : null
}

/** What was typed into a field for a value like `before`; throws when it does not fit. */
export function parse(text: string, before: Json): Json {
  if (typeof before === 'number') {
    const value = Number(text.trim())
    if (text.trim() === '' || Number.isNaN(value)) throw new Error('This has to be a number.')
    return value
  }
  if (typeof before === 'string') return text
  const parts = partsOf(before)
  if (parts && !text.trim().startsWith('{')) {
    const numbers = text.trim().split(/\s*[,;x×*]\s*|\s+/i).map((part) => (part === '' ? NaN : Number(part)))
    if (numbers.length !== parts.length || numbers.some(Number.isNaN)) throw new Error(`Type it like this: ${editable(before)}`)
    const { type } = before as { type: string }
    if (!type.endsWith('F') && !numbers.every(Number.isInteger)) throw new Error(`A ${type} has whole numbers.`)
    return { ...(before as object), ...Object.fromEntries(parts.map((part, i) => [part, numbers[i]])) } as Json
  }
  try {
    return JSON.parse(text) as Json
  } catch {
    throw new Error('This is not valid JSON.')
  }
}

/** The text to edit: like `show`, but nothing is left out. */
export function editable(value: Json): string {
  if (typeof value === 'string') return value
  if (typeof value === 'number') return String(value)
  const parts = partsOf(value)
  if (!parts) return JSON.stringify(value)
  const numbers = parts.map((part) => String((value as Record<string, Json>)[part]))
  const size = numbers.slice(-2).join(' × ')
  return parts.length === 4 ? `${numbers[0]}, ${numbers[1]}, ${size}` : parts[0] === 'width' ? size : numbers.join(', ')
}

export function duration(seconds: number): string {
  if (seconds < 10) return `${seconds.toFixed(1)} s`
  if (seconds < 60) return `${Math.round(seconds)} s`
  return `${Math.floor(seconds / 60)} min ${Math.round(seconds % 60)} s`
}
/** How long after the beginning something was: steps follow each other within hundredths. */
export const offset = (seconds: number) => (seconds < 10 ? `${Math.max(0, seconds).toFixed(2)} s` : duration(seconds))
export const clock = (ms: number) =>
  `${Math.floor(ms / 60000)}:${((ms % 60000) / 1000).toFixed(1).padStart(4, '0')}`
export const dateTime = (seconds: number) =>
  new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' })
export const time = (seconds: number) => new Date(seconds * 1000).toLocaleTimeString()
/** "a", "a and b", "a, b and c" */
export const listed = (parts: readonly string[]) => (parts.length < 2 ? (parts[0] ?? '') : `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}`)
/** The last part of a path. */
export const folderName = (path: string) => path.split(/[\\/]/).filter(Boolean).at(-1) ?? path
export const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`

export const OUTCOME_TONE: Record<Outcome, Tone> = { passed: 'done', failed: 'bad', error: 'bad', stopped: 'paused', skipped: 'waiting' }
export const OUTCOME_WORD: Record<Outcome, string> = {
  passed: 'Passed',
  failed: 'Failed',
  error: 'Error',
  stopped: 'Stopped',
  skipped: 'Skipped',
}

export const OUTCOME_ICON: Record<Outcome, IconName> = { passed: 'check', failed: 'x', error: 'alert', stopped: 'stop', skipped: 'pause' }

/** How many tests ended how, what went wrong first: "3 failed, 1 passed, 1 skipped". */
export function outcomes({ passed, failed, error, stopped, skipped }: Record<Outcome, number>): string {
  return Object.entries({ failed: failed + error, passed, skipped, stopped })
    .filter(([, count]) => count > 0)
    .map(([word, count]) => `${count} ${word}`)
    .join(', ')
}

/** How bad a message of the application is: of "warning, qt.network" the "warning". */
export const levelOf = (detail: string) => detail.split(',')[0]
