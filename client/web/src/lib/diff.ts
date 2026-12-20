// What differs between two texts, line by line.
export interface Line {
  /** In both, only in the first, or only in the second. */
  kind: 'same' | 'first' | 'second'
  text: string
  /** Its number in the text it is from; for a line in both, in the second. */
  at: number
}

const MOST = 4_000_000 // comparisons; larger differences are shown as one block each

/** All lines of both texts in order; what was replaced has the lines of the first text before those of the second. */
export function compare(first: string, second: string): Line[] {
  const [a, b] = [first.split('\n'), second.split('\n')]
  let start = 0
  while (start < a.length && start < b.length && a[start] === b[start]) start++
  let end = 0
  while (end < Math.min(a.length, b.length) - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end++
  const same = (i: number): Line => ({ kind: 'same', text: b[i], at: i + 1 })
  return [
    ...b.slice(0, start).map((_, i) => same(i)),
    ...middle(a.slice(start, a.length - end), b.slice(start, b.length - end), start),
    ...b.slice(b.length - end).map((_, i) => same(b.length - end + i)),
  ]
}

function middle(a: string[], b: string[], before: number): Line[] {
  const [n, m] = [a.length, b.length]
  const only = (kind: 'first' | 'second', i: number): Line => ({ kind, text: (kind === 'first' ? a : b)[i], at: before + i + 1 })
  if (n * m > MOST) return [...a.map((_, i) => only('first', i)), ...b.map((_, i) => only('second', i))]
  // How many lines the rest of both has in common, from each place on.
  const common = new Uint32Array((n + 1) * (m + 1))
  const place = (i: number, j: number) => i * (m + 1) + j
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      common[place(i, j)] = a[i] === b[j] ? common[place(i + 1, j + 1)] + 1 : Math.max(common[place(i + 1, j)], common[place(i, j + 1)])
  const lines: Line[] = []
  let [i, j] = [0, 0]
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) lines.push({ kind: 'same', text: b[j], at: before + ++j }), i++
    else if (i < n && (j === m || common[place(i + 1, j)] >= common[place(i, j + 1)])) lines.push(only('first', i++))
    else lines.push(only('second', j++))
  }
  return lines
}

/** Only what differs, with some lines around it; null stands for lines in between that are the same. */
export function shorten(lines: Line[], around = 3): (Line | null)[] {
  const near = new Set<number>()
  lines.forEach((line, i) => {
    if (line.kind !== 'same') for (let k = i - around; k <= i + around; k++) near.add(k)
  })
  const found: (Line | null)[] = []
  lines.forEach((line, i) => {
    if (near.has(i)) found.push(line)
    else if (found.at(-1) !== null) found.push(null)
  })
  return found
}
