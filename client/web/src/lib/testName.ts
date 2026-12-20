// The name of a test, as somebody types it into a field.
import { listed } from './format'

/** What was meant: `log in`, `test_log-in` and `test_log_in.py` are all the test `test_log_in`. */
export const testName = (typed: string) => `test_${typed.trim().replace(/\.py$/, '').replace(/^test_/, '').replace(/[\s-]+/g, '_')}`

/** What is wrong in it, for the one who types it; empty when nothing is. */
export function wrongInName(typed: string): string {
  const wrong = [...new Set(testName(typed).match(/[^A-Za-z0-9_]/gu))]
  return wrong.length === 0 ? '' : `A name cannot have ${listed(wrong.map((sign) => `“${sign}”`))}. It has letters from a to z, digits and underscores.`
}
/** There is something in it, and nothing is wrong. */
export const isTestName = (typed: string) => testName(typed) !== 'test_' && wrongInName(typed) === ''
