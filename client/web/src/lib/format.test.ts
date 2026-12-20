import { describe, expect, it } from 'vitest'
import { clock, duration, editable, offset, outcomes, parse, show } from './format'

describe('values', () => {
  it('shows Qt types in short', () => {
    expect(show({ type: 'QRect', x: 1, y: 2, width: 30, height: 4 })).toBe('1, 2, 30 × 4')
    expect(show({ type: 'QSize', width: 3, height: 4 })).toBe('3 × 4')
    expect(show({ type: 'QColor', red: 1 })).toBe('QColor(red: 1)')
    expect(show([1, 'a', null])).toBe('[1, a, ]')
    expect(show(0.30000000000000004)).toBe('0.3')
  })

  it('takes back what was typed in the kind of the value', () => {
    expect(parse(' 42 ', 1)).toBe(42)
    expect(() => parse('', 1)).toThrow('number')
    expect(() => parse('4x', 1)).toThrow('number')
    expect(parse(' 42 ', 'text')).toBe(' 42 ')
    const rect = { type: 'QRect', x: 1, y: 2, width: 3, height: 4 }
    expect(parse(editable(rect), rect)).toEqual(rect)
    expect(() => parse('{', rect)).toThrow('JSON')
  })

  it('takes positions and sizes as they are shown', () => {
    const rect = { type: 'QRect', x: 1, y: 2, width: 3, height: 4 }
    expect(editable(rect)).toBe('1, 2, 3 × 4')
    expect(parse('10, -20, 300 × 40', rect)).toEqual({ type: 'QRect', x: 10, y: -20, width: 300, height: 40 })
    expect(parse('10 20 300x40', rect)).toEqual({ type: 'QRect', x: 10, y: 20, width: 300, height: 40 })
    expect(parse('{"type": "QRect", "x": 5, "y": 2, "width": 3, "height": 4}', rect)).toEqual({ ...rect, x: 5 })
    expect(() => parse('10, 20', rect)).toThrow('1, 2, 3 × 4')
    expect(() => parse('1.5, 2, 3 × 4', rect)).toThrow('whole numbers')
    expect(parse('3*4', { type: 'QSize', width: 1, height: 1 })).toEqual({ type: 'QSize', width: 3, height: 4 })
    const exact = { type: 'QPointF', x: 0.123456, y: 1e-7 }
    expect(parse(editable(exact), exact)).toEqual(exact) // nothing is lost by looking at it
  })

  it('counts how tests ended, what went wrong first', () => {
    expect(outcomes({ passed: 2, failed: 1, error: 2, stopped: 0, skipped: 1 })).toBe('3 failed, 2 passed, 1 skipped')
    expect(outcomes({ passed: 0, failed: 0, error: 0, stopped: 4, skipped: 0 })).toBe('4 stopped')
  })

  it('writes times', () => {
    expect(clock(61_250)).toBe('1:01.3')
    expect(duration(3.21)).toBe('3.2 s')
    expect(duration(95)).toBe('1 min 35 s')
  })
})

it('writes how long after the beginning a step was', () => {
  expect([offset(-0.001), offset(0.016), offset(9.994), offset(12.4), offset(75)]).toEqual(['0.00 s', '0.02 s', '9.99 s', '12 s', '1 min 15 s'])
})
