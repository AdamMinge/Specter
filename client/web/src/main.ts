import { mount } from 'svelte'
import { get } from 'svelte/store'
import './styles/app.css'
import App from './App.svelte'
import { stripTokenFromUrl } from './lib/api'
import { installCloseHook } from './lib/closing.svelte'
import { applyTheme, theme } from './lib/theme'

// The chosen theme before anything is drawn, so that a light choice does not flash dark.
applyTheme(get(theme))
// The cookie is set by now; the token must not stay in the address bar or the history.
stripTokenFromUrl()
// The launcher asks this when the window is closed; it must exist before the app has loaded anything.
installCloseHook(window)

export default mount(App, { target: document.getElementById('app')! })
