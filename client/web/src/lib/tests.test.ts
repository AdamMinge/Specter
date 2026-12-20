import { expect, it } from 'vitest'
import { matches } from './tests'

it('takes parts of names, and tags', () => {
  const of = (filter: string) => matches(filter, 'test_Login_twice', ['Smoke', 'slow'])
  for (const filter of ['', ' ', 'login', 'twice log', '#smoke', '#sm login', '#']) expect(of(filter), filter).toBe(true)
  for (const filter of ['logout', 'login out', '#login', 'smoke', '#smoke #fast']) expect(of(filter), filter).toBe(false)
  expect(matches('#', 'test_a', [])).toBe(false)
})
