// Tests by their tags, as `Suite.select` does it on the server.
import type { TestInfo } from './types'

/** The tests of every tag; the tag that most of them have comes first. */
export function testsByTag(infos: Record<string, TestInfo>): [string, string[]][] {
  const found = new Map<string, string[]>()
  for (const [test, { tags }] of Object.entries(infos)) {
    for (const tag of new Set(tags)) found.set(tag, [...(found.get(tag) ?? []), test])
  }
  return [...found].sort(([a, x], [b, y]) => y.length - x.length || a.localeCompare(b))
}

/** Those with one of the tags, and with none of those written as `~tag`; and those whose tags cannot be read. */
export function withTags(infos: Record<string, TestInfo>, tags: string[]): string[] {
  const unwanted = tags.filter((tag) => tag.startsWith('~')).map((tag) => tag.slice(1))
  const wanted = tags.filter((tag) => !tag.startsWith('~'))
  return Object.keys(infos).filter((test) => {
    const { readable, tags: has } = infos[test]
    return !readable || (wanted.length === 0 || wanted.some((tag) => has.includes(tag))) && !unwanted.some((tag) => has.includes(tag))
  })
}
