import { expect, test } from 'vitest'
import { testsByTag, withTags } from './tags'
import type { TestInfo } from './types'

const info = (tags: string[], readable = true): TestInfo => ({ readable, tags, skip: null, problems: [] })
const infos = { test_a: info(['smoke']), test_b: info(['smoke', 'slow']), test_c: info([]), test_d: info(['login']) }

test('the tag that most tests have comes first', () => {
  expect(testsByTag(infos)).toEqual([['smoke', ['test_a', 'test_b']], ['login', ['test_d']], ['slow', ['test_b']]])
})

test('tests with a tag, and without one', () => {
  expect(withTags(infos, ['slow', 'login'])).toEqual(['test_b', 'test_d'])
  expect(withTags(infos, ['smoke', '~slow'])).toEqual(['test_a'])
  expect(withTags(infos, ['~smoke'])).toEqual(['test_c', 'test_d'])
})

test('a test that cannot be read always runs along, as on the server', () => {
  expect(withTags({ ...infos, test_e: info([], false) }, ['login'])).toEqual(['test_d', 'test_e'])
})
