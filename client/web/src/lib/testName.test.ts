import { describe, expect, it } from 'vitest'
import { testName, wrongInName } from './testName'

describe('the name of a test', () => {
  it('is what was meant, however it was typed', () => {
    for (const typed of ['log in', 'test_log in', ' log-in ', 'test_log_in.py', 'log   in'])
      expect(testName(typed)).toBe('test_log_in')
    expect(testName('Log in')).toBe('test_Log_in')
  })

  it('says which signs it cannot have', () => {
    expect(wrongInName('log in')).toBe('')
    expect(wrongInName('')).toBe('')
    expect(wrongInName('größe: 2')).toBe('A name cannot have “ö”, “ß” and “:”. It has letters from a to z, digits and underscores.')
  })
})
