// What a check of a property compares with, and how.
import { editable, parse } from './format'
import type { Comparison, Json } from './types'

const WORDS: Record<Comparison, string> = { equals: 'equals', differs: 'differs from', contains: 'contains', matches: 'matches the pattern' }

/** The ways to compare that can come true for a value like this one. */
export function comparisons(value: Json): [Comparison, string][] {
  const ways: Comparison[] =
    typeof value === 'string' ? ['equals', 'differs', 'contains', 'matches'] : Array.isArray(value) ? ['equals', 'differs', 'contains'] : ['equals', 'differs']
  return ways.map((way) => [way, WORDS[way]])
}

/** A pattern that matches just this text. */
export const asPattern = (text: string) => `^${text.replace(/[\\^$.|?*+()[\]{}]/g, '\\$&')}$`

/** What is compared with the value: for a list that is to contain something, one of its entries. */
const wantedFor = (value: Json, how: Comparison): Json => (how === 'contains' && Array.isArray(value) ? (value[0] ?? '') : value)

/** What to expect, as the value is now: the text for a field. */
export function proposal(value: Json, how: Comparison): string {
  if (how === 'matches' && typeof value === 'string') return asPattern(value)
  return editable(wantedFor(value, how))
}
/** What was typed as the expected value; throws when it does not fit. */
export const expected = (text: string, value: Json, how: Comparison): Json => parse(text, wantedFor(value, how))
