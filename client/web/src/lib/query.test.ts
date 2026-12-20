import { describe, expect, it } from 'vitest'
import { exactly, inWords, partsOf, readable, restOf, plain, proposal, queryOf, sameQuery, typeOf } from './query'

const SMALL = '{"properties":{"objectName":"addButton"},"type":"^QPushButton$"}'
const EXACT =
  '{"order_index":4,"path":"^personForm/addButton$","properties":{"enabled":true,"objectName":"addButton","text":"Add (1)"},"type":"^QPushButton$"}'

describe('queries in parts', () => {
  it('takes one apart and puts it together again', () => {
    const parts = partsOf(EXACT)!
    expect(parts.map((part) => part.name)).toEqual(['type', 'objectName', 'text', 'path', 'order_index', 'enabled'])
    expect(queryOf(parts)).toBe(EXACT)
    expect(queryOf(parts.map((part) => ({ ...part, on: ['type', 'objectName'].includes(part.name) })))).toBe(SMALL)
  })
  it('tells what is not a query', () => {
    for (const text of ['', 'addButton', '[1]', 'null', '{"properties": 3}', '{"properties": [1]}']) expect(partsOf(text)).toBeNull()
    expect(partsOf('{}')).toEqual([])
  })
  it('proposes the smallest query, with the rest at hand', () => {
    const parts = proposal(EXACT, '{"occurrence":2,"type":"^QPushButton$"}')
    expect(parts.filter((part) => part.on).map((part) => part.name)).toEqual(['type', 'occurrence'])
    expect(parts).toHaveLength(7)
  })
  it('keeps a property apart from a condition of the same name', () => {
    const query = '{"properties":{"type":"round"},"type":"^Shape$"}'
    expect(queryOf(partsOf(query)!)).toBe(query)
    expect(typeOf(query)).toBe('Shape')
  })
})

describe('patterns', () => {
  it('shows the text of one that only this text matches', () => {
    for (const text of ['QPushButton', 'a.b(c)[0]', 'C:\\x', '', 'two\nlines']) expect(plain(exactly(text))).toBe(text)
    for (const pattern of ['Button', '^Q.*Button$', '^a|b$']) expect(plain(pattern)).toBeNull()
  })
})

it('compares queries by what they say', () => {
  expect(sameQuery(SMALL, '{ "type": "^QPushButton$", "properties": {"objectName": "addButton"} }')).toBe(true)
  expect(sameQuery(SMALL, EXACT)).toBe(false)
  expect(sameQuery('x', 'x')).toBe(true)
})

it('says in words what a query looks for', () => {
  expect(inWords(SMALL)).toBe('QPushButton “addButton”')
  expect(inWords('{"type":"^QMenu$"}')).toBe('QMenu')
  expect(inWords('{"path":"x"}')).toBe('object')
  expect(inWords('nonsense')).toBe('nonsense')
})

it('says what else a query asks for', () => {
  expect(restOf(SMALL)).toBe('')
  expect(restOf(EXACT)).toBe('text “Add (1)”, path “personForm/addButton”, place in its parent 4, enabled true')
  expect(restOf('{"type":"^QLabel$","path":"Form/.*"}')).toBe('path Form/.*')
  expect(restOf('{"type":"^QLabel$","occurrence":2}')).toBe('number 2 of several')
  expect(restOf('nonsense')).toBe('')
})

describe('a message with queries in it', () => {
  it('is told in words', () => {
    expect(readable(`addButton was not found within 5 seconds: no object matches ${SMALL}`)).toBe('addButton was not found within 5 seconds: no object matches QPushButton “addButton”')
    const tricky = '{"properties":{"text":"a } \\" {b"},"type":"^QLabel$"}'
    expect(readable(`2 objects match ${tricky}, and it must match exactly one`)).toBe('2 objects match QLabel “a } " {b”, and it must match exactly one')
  })
  it('keeps everything that is no query', () => {
    for (const text of ['{"a": 1} is not {"b": 2}', 'a { b', 'a } b {"type', '{"type": "round"}', 'nothing', '']) expect(readable(text)).toBe(text)
  })
})
