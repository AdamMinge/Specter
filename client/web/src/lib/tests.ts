// Which tests a filter means.

/** Every word has to be a part of the name, or with `#` the beginning of a tag; capitals do not count. */
export function matches(filter: string, name: string, tags: readonly string[]): boolean {
  const words = filter.toLowerCase().split(/\s+/).filter(Boolean)
  return words.every((word) =>
    word.startsWith('#') ? tags.some((tag) => tag.toLowerCase().startsWith(word.slice(1))) : name.toLowerCase().includes(word),
  )
}
