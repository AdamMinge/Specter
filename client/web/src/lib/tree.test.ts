import { describe, expect, it } from 'vitest'
import { Tree } from './tree'
import type { TreeNode } from './types'

const node = (id: string, parent: string | null, order = 0, more: Partial<TreeNode> = {}): TreeNode => ({
  id,
  parent,
  type: 'QWidget',
  name: id,
  label: '',
  visible: true,
  enabled: true,
  order,
  ...more,
})
const set = (...nodes: TreeNode[]) => nodes.map((n) => ({ op: 'set' as const, node: n }))
const ids = (tree: Tree, opened: string[], filter = '') =>
  tree.rows(new Set(opened), filter).map((row) => `${'.'.repeat(row.depth)}${row.node.id}`)

describe('Tree', () => {
  it('shows children in the order of the application, whatever the order they came in', () => {
    const tree = new Tree()
    tree.apply(true, set(node('b', 'w', 1), node('w', null), node('a', 'w', 0)))
    expect(ids(tree, [])).toEqual(['w'])
    expect(ids(tree, ['w'])).toEqual(['w', '.a', '.b'])
  })

  it('takes in changes: moved, renamed, removed', () => {
    const tree = new Tree()
    tree.apply(true, set(node('w', null), node('a', 'w', 0), node('b', 'w', 1)))
    tree.apply(false, [...set(node('b', 'a', 0, { name: 'moved' })), { op: 'remove', id: 'nobody' }])
    expect(ids(tree, ['w', 'a'])).toEqual(['w', '.a', '..b'])
    tree.apply(false, [{ op: 'remove', id: 'b' }])
    expect(tree.rows(new Set(['w', 'a'])).find((r) => r.node.id === 'a')?.open).toBeNull()
    tree.apply(true, set(node('x', null)))
    expect(ids(tree, ['w'])).toEqual(['x'])
  })

  it('shows an object whose parent is not there (yet) at the top', () => {
    const tree = new Tree()
    tree.apply(true, set(node('child', 'later')))
    expect(ids(tree, [])).toEqual(['child'])
    tree.apply(false, set(node('later', null)))
    expect(ids(tree, ['later'])).toEqual(['later', '.child'])
  })

  it('filters by name, type and text, with everything that leads there', () => {
    const tree = new Tree()
    tree.apply(true, set(node('w', null), node('box', 'w'), node('ok', 'box', 0, { type: 'QPushButton', label: 'Save it' }), node('no', 'w', 1)))
    expect(ids(tree, [], 'pushb SAVE')).toEqual(['w', '.box', '..ok'])
    expect(tree.rows(new Set(), 'save').map((r) => r.passing)).toEqual([true, true, false])
    expect(ids(tree, [], 'nothing')).toEqual([])
  })

  it('does not hang on objects that contain each other', () => {
    const tree = new Tree()
    tree.apply(true, set(node('a', 'b'), node('b', 'a'), node('w', null)))
    expect(tree.pathTo('a').length).toBe(2)
    expect(ids(tree, ['a', 'b', 'w'], 'a')).toEqual([])
    expect(ids(tree, ['a', 'b', 'w'])).toEqual(['w'])
  })

  it('handles a deep chain', () => {
    const tree = new Tree()
    const chain = Array.from({ length: 20_000 }, (_, i) => node(`n${i}`, i === 0 ? null : `n${i - 1}`))
    tree.apply(true, set(...chain))
    expect(tree.rows(new Set(chain.map((n) => n.id)))).toHaveLength(20_000)
  })
})
