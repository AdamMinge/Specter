// A query in parts: what it asks of an object, one condition after the other, to be switched on and off.
import { show } from './format'
import type { Json } from './types'

export interface Part {
  /** "type", "path", "order_index", "occurrence", or the name of a property. */
  name: string
  property: boolean
  value: Json
  on: boolean
}

/** The characters that mean something in a pattern; the server escapes the same ones. */
const META = /[\\^$.|?*+()[\]{}]/g
const PATTERNS = ['type', 'path']
/** The conditions a person thinks of first come first. */
const ORDER = ['type', 'objectName', 'text', 'title', 'path', 'occurrence', 'order_index']
const WORDS: Record<string, string> = {
  type: 'Type',
  objectName: 'Object name',
  text: 'Text',
  title: 'Title',
  path: 'Path',
  occurrence: 'Which one of several',
  order_index: 'Place in its parent',
}

export const wordFor = (part: string) => WORDS[part] ?? part
export const isPattern = (part: Part) => !part.property && PATTERNS.includes(part.name)

/** A pattern that only this text matches. */
export const exactly = (text: string) => `^${text.replace(META, '\\$&')}$`
/** The text of such a pattern; null for one that says more. */
export function plain(pattern: string): string | null {
  const text = pattern.slice(1, -1).replace(/\\(.)/gs, '$1')
  return exactly(text) === pattern ? text : null
}

const placeOf = ({ name }: Part) => (ORDER.includes(name) ? ORDER.indexOf(name) : ORDER.length)

function contentOf(query: string): Record<string, Json> | null {
  try {
    const data = JSON.parse(query) as unknown
    if (data === null || typeof data !== 'object' || Array.isArray(data)) return null
    const { properties } = data as { properties?: unknown }
    if (properties !== undefined && (properties === null || typeof properties !== 'object' || Array.isArray(properties))) return null
    return data as Record<string, Json>
  } catch {
    return null
  }
}

/** The conditions of a query, all of them on; null for a text that is not a query. */
export function partsOf(query: string): Part[] | null {
  const data = contentOf(query)
  if (!data) return null
  const { properties, ...rest } = data
  const part = (property: boolean) => ([name, value]: [string, Json]): Part => ({ name, property, value, on: true })
  return [...Object.entries(rest).map(part(false)), ...Object.entries((properties ?? {}) as Record<string, Json>).map(part(true))].sort(
    (a, b) => placeOf(a) - placeOf(b) || a.name.localeCompare(b.name),
  )
}

/** Everything that can be said of an object; on is what its smallest query asks for. */
export function proposal(exact: string, smallest: string): Part[] {
  const chosen = partsOf(smallest) ?? []
  const same = (a: Part, b: Part) => a.name === b.name && a.property === b.property
  const all = (partsOf(exact) ?? []).map((part) => ({ ...part, on: chosen.some((other) => same(part, other)) }))
  return [...all, ...chosen.filter((part) => !all.some((other) => same(part, other)))].sort((a, b) => placeOf(a) - placeOf(b))
}

/** The query that asks for what is on, written as the server's recorder writes it. */
export function queryOf(parts: Part[]): string {
  const sorted = (some: Part[]) => Object.fromEntries(some.toSorted((a, b) => (a.name < b.name ? -1 : 1)).map((p) => [p.name, p.value]))
  const on = parts.filter((part) => part.on)
  const properties = on.filter((part) => part.property)
  const data: [string, Json][] = Object.entries(sorted(on.filter((part) => !part.property)))
  if (properties.length > 0) data.push(['properties', sorted(properties)])
  return JSON.stringify(Object.fromEntries(data.sort(([a], [b]) => (a < b ? -1 : 1))))
}

/** Whether two queries say the same, whatever their spacing and order. */
export function sameQuery(a: string, b: string): boolean {
  const [one, other] = [partsOf(a), partsOf(b)]
  return one && other ? queryOf(one) === queryOf(other) : a === b
}

/** The type a query asks for; empty when it asks for none, or is not one. */
export function typeOf(query: string): string {
  const type = partsOf(query)?.find((part) => part.name === 'type' && !part.property)?.value
  return typeof type === 'string' ? (plain(type) ?? type) : ''
}

/** The property one would call the object by. */
const nameIn = (parts: Part[]) =>
  ['objectName', 'text', 'title'].map((name) => parts.find((part) => part.property && part.name === name)).find((part) => typeof part?.value === 'string' && part.value !== '')

/** In a few words: `QPushButton "addButton"`. */
export function inWords(query: string): string {
  const parts = partsOf(query)
  if (!parts) return query
  const name = nameIn(parts)
  const type = typeOf(query) || 'object'
  return name ? `${type} “${name.value as string}”` : type
}

/** What a query asks for besides what `inWords` says: `text "Add", place in its parent 4`. */
export function restOf(query: string): string {
  const parts = partsOf(query) ?? []
  const name = nameIn(parts)
  return parts
    .filter((part) => part !== name && (part.property || part.name !== 'type'))
    .map((part) => {
      if (part.name === 'occurrence' && !part.property) return `number ${show(part.value)} of several`
      const text = typeof part.value === 'string' ? (isPattern(part) ? plain(part.value) : part.value) : null
      const word = wordFor(part.name)
      return `${word === part.name ? word : word.toLowerCase()} ${text === null ? show(part.value) : `“${text}”`}`
    })
    .join(', ')
}

/** Where the object that begins at `from` ends; -1 when it does not. */
function endOf(text: string, from: number): number {
  let depth = 0
  let quoted = false
  for (let at = from; at < text.length; at++) {
    const sign = text[at]
    if (quoted && sign === '\\') at++
    else if (sign === '"') quoted = !quoted
    else if (!quoted && sign === '{') depth++
    else if (!quoted && sign === '}' && --depth === 0) return at + 1
  }
  return -1
}
/** A text that came with a message may be anything: it is a query when it asks for a type or a path as the recorder writes them. */
const looksLikeQuery = (text: string) => {
  const data = contentOf(text)
  return data !== null && (typeof data.properties === 'object' || ['type', 'path'].some((name) => typeof data[name] === 'string' && /^\^.*\$$/s.test(data[name])))
}
/** A message of the scripts without the JSON in it: every query is said in words. */
export function readable(message: string): string {
  let told = ''
  let at = 0
  for (let from = message.indexOf('{'); from >= 0; from = message.indexOf('{', at)) {
    const end = endOf(message, from)
    const query = end > 0 ? message.slice(from, end) : ''
    const next = query && looksLikeQuery(query) ? end : from + 1
    told += message.slice(at, from) + (next === end ? inWords(query) : '{')
    at = next
  }
  return told + message.slice(at)
}
