import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { enterRows, rows } from './rows'

let list: HTMLElement
let action: ReturnType<typeof rows>
const focused = () => document.activeElement?.textContent || (document.activeElement as HTMLInputElement).ariaLabel
const row = (name: string, readOnly = false) =>
  `<tr id="${name}"><th>${name}</th><td>${readOnly ? '' : `<button>${name} value</button>`}</td><td><button>${name} check</button><button>${name} more</button></td></tr>`

beforeEach(() => {
  document.body.innerHTML = `<button>before</button><table><tbody>${row('a')}${row('b', true)}${row('c')}</tbody></table><button>after</button>`
  list = document.querySelector('table')!
  action = rows(list, { row: 'tr' })
})
afterEach(() => {
  action.destroy()
  document.body.innerHTML = ''
})
const focus = (text: string) => [...document.querySelectorAll('button')].find((button) => button.textContent === text)!.focus()

describe('a list of rows with several controls', () => {
  it('is one stop for Tab, at the place where one was', async () => {
    focus('before')
    await userEvent.tab()
    expect(focused()).toBe('a value')
    await userEvent.keyboard('{ArrowDown}{ArrowDown}')
    await userEvent.tab()
    expect(focused()).toBe('after')
    await userEvent.tab({ shift: true })
    expect(focused()).toBe('c value')
  })

  it('marks the control that stands for it', () => {
    expect([...list.querySelectorAll('[tabindex="0"]')].map((control) => control.textContent)).toEqual(['a value'])
  })

  it('has the arrow keys from row to row, in the same column where there is one', async () => {
    focus('a value')
    await userEvent.keyboard('{ArrowDown}')
    expect(focused()).toBe('b check') // it has no value to change
    await userEvent.keyboard('{ArrowDown}')
    expect(focused()).toBe('c value')
    await userEvent.keyboard('{ArrowRight}{ArrowRight}{ArrowRight}')
    expect(focused()).toBe('c more')
    await userEvent.keyboard('{Home}')
    expect(focused()).toBe('a more')
    await userEvent.keyboard('{End}{ArrowLeft}{ArrowUp}')
    expect(focused()).toBe('b check')
  })

  it('leaves the keys of a field to the field', async () => {
    document.querySelector('#a td')!.innerHTML = '<input aria-label="field" value="abc">'
    document.querySelector('input')!.focus()
    await userEvent.keyboard('{ArrowDown}')
    expect(focused()).toBe('field')
  })

  it('keeps its place while rows come and go', async () => {
    focus('c check')
    focus('before')
    document.querySelector('#a')!.remove()
    document.querySelector('#c td:last-child')!.innerHTML = '<button>c check, again</button>'
    await Promise.resolve()
    await userEvent.tab()
    expect(focused()).toBe('c check, again')
    focus('before')
    document.querySelector('tbody')!.innerHTML = row('d')
    await Promise.resolve()
    await userEvent.tab()
    expect(focused()).toBe('d value')
  })

  it('is entered at its first row from a filter', () => {
    focus('c more')
    enterRows(list)
    expect(focused()).toBe('a value')
  })

  it('begins at what is open, and at the control that matters', async () => {
    document.body.innerHTML = `<button>before</button><ul>${['a', 'b'].map((name) => `<li><input type="checkbox" aria-label="${name} box"><button class="file">${name} file</button></li>`).join('')}</ul>`
    const ul = document.querySelector('ul')!
    const other = rows(ul, { row: 'li', main: '.file', begin: '[aria-current]' })
    ul.querySelectorAll('.file')[1].setAttribute('aria-current', 'true')
    await Promise.resolve()
    focus('before')
    await userEvent.tab()
    expect(focused()).toBe('b file')
    await userEvent.keyboard('{ArrowUp}')
    expect(focused()).toBe('a file')
    await userEvent.keyboard('{ArrowLeft}')
    expect(focused()).toBe('a box')
    other.destroy()
  })
})
