// The colour theme: automatic (the default, follows the system), Graphite dark, or light. A UI preference; the
// stylesheet does the rest from `data-theme` on the root element (see styles/tokens.css).
import { get, type Writable, writable } from 'svelte/store'
import { keep, kept } from './kept'

export type ThemeChoice = 'auto' | 'light' | 'dark'

export const THEME_KEY = 'theme'
export const DEFAULT_THEME: ThemeChoice = 'auto'

const isChoice = (value: unknown): value is ThemeChoice => value === 'auto' || value === 'light' || value === 'dark'

/** The choice of the last time, or the default when there is none. */
export function storedTheme(): ThemeChoice {
  const value = kept<unknown>(THEME_KEY, DEFAULT_THEME)
  return isChoice(value) ? value : DEFAULT_THEME
}

/** Shows the page in the theme. */
export function applyTheme(choice: ThemeChoice, root: HTMLElement = document.documentElement): void {
  root.dataset.theme = choice
}

function createTheme(): Writable<ThemeChoice> {
  const store = writable<ThemeChoice>(storedTheme())
  const set = (choice: ThemeChoice) => {
    keep(THEME_KEY, choice)
    applyTheme(choice)
    store.set(choice)
  }
  return {
    subscribe: store.subscribe,
    set,
    update: (fn) => set(fn(get(store))),
  }
}

/** The chosen theme. Setting it stores the choice and applies it; main.ts applies the starting one before mounting. */
export const theme = createTheme()
