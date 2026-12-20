// Environment variables as a person writes them: one NAME=value in each line.

export function asLines(variables: Record<string, string>): string {
  return Object.entries(variables)
    .map(([name, value]) => `${name}=${value}`)
    .join('\n')
}

/** `wrong`: the first line that is none, or ''. */
export function fromLines(text: string): { variables: Record<string, string>; wrong: string } {
  const variables: Record<string, string> = {}
  let wrong = ''
  for (const line of text.split(/\r?\n/)) {
    if (line.trim() === '') continue
    const at = line.indexOf('=')
    const name = line.slice(0, Math.max(at, 0)).trim()
    if (name) variables[name] = line.slice(at + 1)
    else wrong ||= line.trim()
  }
  return { variables, wrong }
}
