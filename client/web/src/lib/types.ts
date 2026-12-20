// The shapes of the API (see specter_app/routes/ and the services' snapshots).

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json }
export type Tone = 'attention' | 'running' | 'waiting' | 'paused' | 'done' | 'bad'

export interface AppInfo {
  pid: number
  name: string
  path: string
  host: string
  port: number
  launched: boolean
  /** It is no process of this computer. */
  elsewhere: boolean
}
export interface Connection {
  state: 'idle' | 'connecting' | 'connected' | 'lost'
  app: AppInfo | null
  message: string
}
export interface Process {
  pid: number
  name: string
  path: string
  started: number
  /** It uses Qt's widgets, as far as the system tells. */
  qt: boolean
}

export interface TreeNode {
  id: string
  parent: string | null
  type: string
  name: string
  label: string
  visible: boolean
  enabled: boolean
  order: number
  widget?: boolean
}
export type TreeChange = { op: 'set'; node: TreeNode } | { op: 'remove'; id: string }

export interface Property {
  name: string
  value: Json
  read_only: boolean
}
export type PropertyChange =
  | { op: 'set'; name: string; value: Json; read_only?: boolean }
  | { op: 'remove'; name: string }
export interface Selected {
  id: string
  type: string
  path: string
  name: string
  /** The smallest query that finds it and nothing else. */
  query: string
  /** The query with everything that can be said of it. */
  exact: string
  window: string
  properties: Property[]
}
export interface Method {
  name: string
  parameters: { name: string; default: Json }[]
}
export interface Preview {
  object: string
  target: string
  seq: number
  empty: boolean
  width: number
  height: number
  scale: number
  frame: { x: number; y: number; width: number; height: number } | null
}
export type Scope = 'object' | 'window'

export interface Recorder {
  state: 'idle' | 'recording' | 'stopped'
  truncated: boolean
  problem: string
  count: number
  saved: string
  held: number
  /** What undoing would undo, in words; empty: nothing. */
  undo: string
  redo: string
  /** What became of the steps when they were replayed the last time. */
  replay: Replay | null
}
export interface Replay {
  /** Empty while it runs. */
  outcome: '' | Outcome
  message: string
  /** The seq of the step that runs, or ran last. */
  step: number | null
  /** `missing`: the query that did not find its object, or found several. */
  failures: { seq: number | null; text: string; detail: string; missing: string }[]
}
export interface RecEvent {
  seq: number
  t_ms: number
  action: string
  object: string
  query: string
  /** The suite's object map has this object already. */
  known: boolean
  args: Record<string, Json>
  raw: boolean
  line: string
}
export interface Addition {
  action: 'checkProperty' | 'checkExists' | 'checkMissing' | 'checkCell' | 'checkTable' | 'checkPicture' | 'comment' | 'screenshot'
  /** checkProperty: name, expected, how?; checkCell: row, column, expected, number? (of the row, for when its text is not
   *  its alone); checkTable: columns?; checkPicture: name, tolerance?, overwrite?; comment: text; screenshot: title. */
  args?: Record<string, Json>
}
/** How `checkProperty` compares. */
export type Comparison = 'equals' | 'differs' | 'contains' | 'matches'

/** An entry of a table, a list, a tree, a combo box or a tab bar. */
export interface Item {
  text: string
  row: number
  column: number
  /** Of the entry above it in a tree; empty at the top. */
  parent: string
  /** For `api.items` to have the entries below this one. */
  below: string
  /** The texts that lead to its row: "Fruit/Apple", with "\/" for a slash inside a text. */
  path: string
  checked: boolean | 'partially' | null
  selected: boolean
  enabled: boolean
  children: number
  value: Json
}
export interface Items {
  row_count: number
  column_count: number
  columns: string[]
  items: Item[]
}

export interface Variable {
  name: string
  type: string
  /** In short; `api.evaluate` has the whole. */
  value: string
}
export interface Frame {
  file: string
  line: number
  function: string
  variables: Variable[]
}
export interface Script {
  state: 'idle' | 'running' | 'paused' | 'stopping'
  name: string
  file: string
  line: number | null
  stack: Frame[]
  reason: string
  outcome: '' | Outcome
  message: string
  /** Why the condition of the breakpoint it stands at could not be told. */
  problem: string
  /** The checks that failed, and the error that ended it. */
  failures: Failure[]
}
export interface Failure {
  file: string
  line: number
  text: string
  detail: string
  /** The query that did not find its object, or found several. */
  missing: string
}
export interface Breakpoint {
  line: number
  condition: string
}
/** As the server has it: `at` is the line where it stops (0: there is no code), `error` what is wrong in the condition. */
export interface PlacedBreakpoint extends Breakpoint {
  at: number
  error: string
}
/** The value of an expression, or (not `ok`) why there is none. */
export interface Evaluated {
  ok: boolean
  text: string
  type: string
  /** Of a text: how it reads, without quotes and escapes. */
  plain: string | null
}
/** What cannot work in a file, told before it runs. Lines count from 1, columns from 0, in characters. */
export interface Finding {
  line: number
  column: number
  end_line: number
  end_column: number
  message: string
  /** What to write there instead, when that is clear. */
  proposal: string
}
export type Outcome = 'passed' | 'failed' | 'error' | 'stopped' | 'skipped'
export type Control = 'pause' | 'resume' | 'step' | 'next' | 'finish' | 'stop'

export interface ConsoleLine {
  id: number
  stream: string
  text: string
  detail: string
  file: string
  line: number
  t: number
  image: number | null
  /** Of a test with data: which of its rows ran. */
  case: string
  /** The test that ran when it came, or ''. */
  test: string
}

/** How an application is started. */
export interface Program {
  path: string
  args: string
  /** The process to attach to, when the application is started by a launcher. */
  subprocess: string
  /** Where it runs; '': where it is. */
  folder: string
  /** Beside the user's own variables. */
  environment: Record<string, string>
  /** Seconds it may take until it can be tested, and seconds it has to quit. */
  start_timeout: number
  close_timeout: number
}
export type SuiteApp = Program & { restart: boolean }
/** How the tests are run. */
export interface RunSettings {
  /** Seconds one test may take; 0: as long as it likes. */
  timeout: number
  /** How often a test that failed is run again. */
  retries: number
  /** Older results are deleted; 0: none are. */
  keep_runs: number
}
/** What a test's file says about itself. */
export interface TestInfo {
  tags: string[]
  /** Why it is not run (empty: it does not say), or null: it is. */
  skip: string | null
  problems: string[]
  /** Else nothing is known of it: it is no Python. */
  readable: boolean
}
export interface Suite {
  path: string
  name: string
  tests: string[]
  infos: Record<string, TestInfo>
  settings: RunSettings
  files: { name: string; version: string }[]
  app: SuiteApp
  app_path: string
  app_folder: string
  problem: string
}
export interface NameEntry {
  symbol: string
  query: string
  line: number
  uses: number
}

export interface TestSummary {
  name: string
  outcome: '' | Outcome
  message: string
  file: string
  line: number
  /** 0: it did not get its turn. */
  started: number
  duration: number
  /** More than 1: it failed at first. */
  attempts: number
  /** What to know about it, whatever its outcome. */
  notes: string[]
}
export interface Run {
  id: string
  state: 'running' | 'stopping' | 'finished'
  current: string | null
  started: number
  finished: number
  outcome: '' | Outcome
  app: string
  /** Every step has its picture. */
  trace: boolean
  message: string
  tests: TestSummary[]
}
export interface Entry {
  kind: string
  text: string
  detail: string
  file: string
  line: number
  t: number
  image: string | null
  case: string
  /** Of a failed `checkPicture`: the picture it was to look like, and what differs. */
  expected: string | null
  difference: string | null
  picture_name: string
  missing: string
  attempt: number
}
export type Counts = Record<Outcome, number>
export interface RunSummary {
  id: string
  started: number
  finished: number
  outcome: '' | Outcome
  counts: Counts
  state: string
  app: string
  trace: boolean
  message: string
  tests: string[]
}
/** What became of a test in one run. */
export interface PastRun {
  run: string
  started: number
  outcome: Outcome
  duration: number
  attempts: number
  message: string
}
/** The search for every name of the object map in the application. */
export interface NamesSearch {
  looking: boolean
  done: number
  total: number
  /** How many objects each name finds; -1: its query is refused. Those not looked for yet are not there. */
  found: Record<string, number>
  problem: string
}
/** What a query finds in the application. */
export interface Shown {
  count: number
  /** The first of them, and where they are in the picture. */
  ids: string[]
  picture: { seq: number; width: number; height: number } | null
  frames: Record<string, { x: number; y: number; width: number; height: number }>
  /** When it finds nothing: how many it would find without one of its conditions. */
  without: { part: string; count: number }[]
}
export interface Found {
  file: string
  line: number
  column: number
  text: string
}
export interface RunDetail {
  id: string
  started: number
  finished: number
  state: string
  app: string
  outcome: '' | Outcome
  counts: Counts
  trace: boolean
  message: string
  /** What happened outside of the tests. */
  entries: Entry[]
  /** `output` is not empty: the application printed something, see `api.output`. */
  tests: TestDetail[]
}
export type TestDetail = TestSummary & { entries: Entry[]; tags: string[]; output: string }

export interface Settings {
  library: string
  library_used: string
  library_source: string
  library_exists: boolean
  host: string
  port: number
  recent_apps: Program[]
  /** host:port that was connected to last by its address, or ''. */
  reached: string
  recent_suites: string[]
  /** AI assistants may work in this window. */
  assistants: boolean
}

/** The AI assistants that work in this window, and what one of them did last. */
export interface Assistant {
  enabled: boolean
  names: string[]
  /** `refused`: why the window did not let it, for unsaved text. */
  last: { text: string; t: number; refused?: string } | null
}

export type Message =
  | { type: 'connection'; connection: Connection }
  | { type: 'settings'; settings: Settings }
  | { type: 'suite'; suite: Suite | null }
  | { type: 'names_search'; names_search: NamesSearch }
  | { type: 'tree'; reset: boolean; changes: TreeChange[] }
  | { type: 'objects'; problem: string }
  | { type: 'properties'; object: string; changes: PropertyChange[] }
  | { type: 'preview'; preview: Preview | null }
  | { type: 'marker'; on: boolean }
  | { type: 'picked'; id: string; final: boolean }
  | { type: 'recorder'; recorder: Recorder }
  | { type: 'recorder_events'; start: number; events: RecEvent[] }
  | { type: 'script'; script: Script }
  | { type: 'breakpoints'; breakpoints: Record<string, PlacedBreakpoint[]> }
  | { type: 'run'; run: Run | null }
  | { type: 'console'; reset: boolean; lines: ConsoleLine[]; /** Older ones that are not kept. */ dropped: number }
  | { type: 'assistant'; assistant: Assistant }
  | { type: 'ready' }
  | { type: 'resync' }
