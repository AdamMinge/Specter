// The application's object tree: kept up to date from the server's changes, and laid out as the rows one sees.
import type { TreeChange, TreeNode } from './types'

export interface Row {
  node: TreeNode
  depth: number
  /** null: it has no children. */
  open: boolean | null
  /** It is here because of what is in it, not because it matches the filter itself. */
  passing: boolean
}

export class Tree {
  readonly nodes = new Map<string, TreeNode>()
  private children: Map<string | null, TreeNode[]> | null = null

  apply(reset: boolean, changes: TreeChange[]): void {
    if (reset) this.nodes.clear()
    for (const change of changes) {
      if (change.op === 'set') this.nodes.set(change.node.id, change.node)
      else this.nodes.delete(change.id)
    }
    this.children = null
  }

  /** The children in the application's order; objects whose parent is not known (yet) are at the top. */
  childrenOf(id: string | null): TreeNode[] {
    if (this.children === null) {
      this.children = new Map()
      for (const node of this.nodes.values()) {
        const parent = node.parent !== null && this.nodes.has(node.parent) ? node.parent : null
        const siblings = this.children.get(parent)
        if (siblings) siblings.push(node)
        else this.children.set(parent, [node])
      }
      for (const siblings of this.children.values()) siblings.sort((a, b) => a.order - b.order)
    }
    return this.children.get(id) ?? []
  }

  /** From the outermost to the object itself. */
  pathTo(id: string): TreeNode[] {
    const path: TreeNode[] = []
    const seen = new Set<string>()
    let node = this.nodes.get(id)
    while (node && !seen.has(node.id)) {
      seen.add(node.id)
      path.unshift(node)
      node = node.parent === null ? undefined : this.nodes.get(node.parent)
    }
    return path
  }

  /** The rows to show: what is in an open object, or with a filter what matches and everything that leads there. */
  rows(opened: ReadonlySet<string>, filter = ''): Row[] {
    const rows: Row[] = []
    const words = filter.toLowerCase().split(/\s+/).filter(Boolean)
    if (words.length === 0) {
      // not recursive: a chain of layouts in a real application can be deep
      const stack = [...this.childrenOf(null)].reverse().map((node) => ({ node, depth: 0 }))
      while (stack.length > 0) {
        const { node, depth } = stack.pop()!
        const children = this.childrenOf(node.id)
        const open = children.length === 0 ? null : opened.has(node.id)
        rows.push({ node, depth, open, passing: false })
        if (open) for (let i = children.length - 1; i >= 0; i--) stack.push({ node: children[i], depth: depth + 1 })
      }
      return rows
    }
    const matching = new Set<string>()
    const wanted = new Set<string>()
    for (const node of this.nodes.values()) {
      const text = `${node.name} ${node.type} ${node.label}`.toLowerCase()
      if (!words.every((word) => text.includes(word))) continue
      matching.add(node.id)
      for (const step of this.pathTo(node.id)) wanted.add(step.id)
    }
    const stack = [...this.childrenOf(null)].reverse().map((node) => ({ node, depth: 0 }))
    while (stack.length > 0) {
      const { node, depth } = stack.pop()!
      if (!wanted.has(node.id)) continue
      const children = this.childrenOf(node.id).filter((child) => wanted.has(child.id))
      rows.push({ node, depth, open: children.length === 0 ? null : true, passing: !matching.has(node.id) })
      for (let i = children.length - 1; i >= 0; i--) stack.push({ node: children[i], depth: depth + 1 })
    }
    return rows
  }
}
