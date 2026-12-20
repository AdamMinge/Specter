// Tracebacks: where a script failed is what one wants to see, not how Specter's library got there.

interface Frame {
  file: string
  lines: string[]
}
/** One traceback of a chain: its frames, and the lines around them. */
interface Block {
  before: string[]
  frames: Frame[]
  after: string[]
}

const FILE = /^ {2}File "(.+)", line \d+/
const plain = (path: string) => path.replaceAll('\\', '/').toLowerCase()

function blocksOf(text: string): Block[] {
  const blocks: Block[] = []
  let block: Block | null = null
  let inFrame = false
  for (const line of text.split('\n')) {
    if (line.startsWith('Traceback (most recent call last)')) {
      block = { before: [line], frames: [], after: [] }
      blocks.push(block)
      inFrame = false
      continue
    }
    if (!block) return []
    const file = FILE.exec(line)?.[1]
    if (file !== undefined && block.after.length === 0) {
      block.frames.push({ file, lines: [line] })
      inFrame = true
    } else if (inFrame && line.startsWith('    ')) block.frames.at(-1)!.lines.push(line)
    else {
      inFrame = false
      block.after.push(line)
    }
  }
  return blocks
}

/** The part of a traceback that is about the files of the suite (or the recording), and how many calls it leaves out. */
export function ownPart(text: string, suite: string): { own: string; left: number } {
  const folder = suite && `${plain(suite).replace(/\/$/, '')}/`
  const isOwn = ({ file }: Frame) => /^<(?!frozen)/.test(file) || (folder !== '' && plain(file).startsWith(folder))
  const blocks = blocksOf(text)
  const shown = blocks.filter((block) => block.frames.some(isOwn))
  const left = blocks.flatMap((block) => block.frames).filter((frame) => !isOwn(frame)).length
  if (shown.length === 0) return { own: text, left: 0 }
  const lines = shown.flatMap((block) => [
    ...block.before,
    ...block.frames.filter(isOwn).flatMap(({ file, lines: [first, ...rest] }) => [
      first.replace(file, file.split(/[\\/]/).at(-1)!),
      ...rest,
    ]),
    ...block.after,
  ])
  return { own: lines.join('\n').trimEnd(), left }
}
