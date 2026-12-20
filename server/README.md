# specter_server

C++/Qt server component of Specter.

A library that is put into a running Qt 6 application and serves the protocol `proto/specter/specter.proto` over gRPC: the tree of objects, their properties and methods, queries, mouse and keyboard, pictures, recording and replay.

## Layout

- `modules/` – server source, headers and resources
  - `inject.cpp`, `module.cpp` – how it starts and ends, and who owns what
  - `server/` – gRPC, its thread, and the way of a call between the two threads
  - `service/` – the calls of the protocol, one file for each service; `value` turns Qt's values into those of the protocol
  - `search/` – ids, queries, and the items of views (`items.h`)
  - `observe/` – what the streams tell: the tree, the properties of one object, its picture
  - `mark/`, `input/`, `record/` – the marker, mouse and keyboard, recording and replay
- `proto/` – protocol definitions
- `docs/` – Doxygen configuration
- `tests/` – unit tests (see [Tests](#tests))

## Build

`./dev build` in the folder above, see the [root README](../README.md). Only what is marked with
`LIB_SPECTER_API` leaves the library, on Linux as on Windows; gRPC and Protobuf in it stay hidden from the application.
`specter_build` is a line in it that says what it was built with, which the client reads before it puts it into an application.

## Start and end

The library may be loaded at any time: before `main()` (`LD_PRELOAD`), before there is a `QApplication`, or into an application that has been running for hours. It leaves a message for the GUI thread, and the server starts there. When there is no `QApplication` yet it starts as soon as there is one. An application without widgets (only a `QCoreApplication`) gets no server, and the log says so.

| Variable | Meaning | Default |
|---|---|---|
| `SPECTER_SERVER_HOST` | Address to listen on: an address or `localhost`; `0.0.0.0` for everybody who can reach this computer | `127.0.0.1` |
| `SPECTER_SERVER_PORT` | Port to listen on; `0` loads the library and starts nothing | `5010` |
| `SPECTER_SERVER_TOKEN` | A secret text. When it is set, every call has to carry it as the metadata `specter-token`, else it ends with `UNAUTHENTICATED`. It is never logged | unset |
| `SPECTER_NATIVE_DIALOGS` | `1` leaves the file, colour and font dialogs of the system in place. Otherwise Qt shows its own while there is a server, as nothing can be seen, recorded or used of the others | unset |

- They are read in the environment of the target process when the server starts.
- Without a token everybody who can reach the port controls the application: it clicks, types, reads and calls methods for them. On `127.0.0.1` these are all users of the computer, otherwise the whole network. The token goes over the network as it is, without encryption.
- Whatever keeps the server from starting (a port that is taken, an address that is none) is an error in the log, which says what to do. The application goes on without a server. An application that never comes to its event loop writes no log at all.
- On Windows the library has to be of the same build as the application's Qt (debug or release). If both builds of Qt are in the process, the log says which library to take.
- When the application runs its event loop a second time, to change the language for example, the server starts again on the same port. Clients have to connect again, and ids and recordings are gone.
- The server ends when the application's event loop has ended, or when its `QApplication` is deleted, whichever comes first. On Linux it also ends when the application calls `exit()`. Open calls and streams end with `UNAVAILABLE`. A client that does not read can delay this by 0.3 s at most. A call that makes the application quit still gets its answer.

## Two threads

gRPC has a thread of its own (`server/loop.h`), and nothing in the application's GUI thread polls.

- gRPC's thread sleeps until a call arrives, and hands it to the GUI thread as an event. Events are also delivered inside nested event loops, so every call works while a dialog or a menu is open.
- gRPC's thread owns the call objects. The GUI thread holds handles, `Reply` and `Stream` (`server/call.h`), which are good in every thread and at every time: what is said to a call that is over is dropped. Neither side waits for the other.
- What feeds a stream is a `StreamSource`. It lives in the GUI thread from the opening of the stream until it is over, whoever ended it.
- A service registers its calls in `start(Calls &)`, one line for each, and the kind says how the call runs:

| Kind | For | Runs | Answers |
|---|---|---|---|
| `read` | questions | GUI thread | when the handler returns |
| `change` | properties, methods | GUI thread | when the handler returns, or after 0.3 s when it still runs in a nested event loop |
| `input` | mouse and keyboard | GUI thread | as `change`, and only after the events that the handler has posted |
| `later` | work that ends elsewhere (`Perform`) | GUI thread | when somebody calls the reply |
| `direct` | what needs nothing of the application (`GetInfo`) | gRPC's thread | at once, also while the application hangs |
| `stream` | streams | GUI thread | |

- A call that opens a modal dialog comes back only when the dialog is closed, and the client that could close it waits for the answer. So `change`, `input` and `Perform` answer after 0.3 s: the answer then means "started".
- An exception in a call becomes the status `INTERNAL` with its text.
- A call whose client has given up before its turn is not done any more.

## Objects

**Ids** are numbers of their own (`search/register.h`). An id is given once, when a client first hears of the object, and is never used again; the next run of the application has others. A client must not read anything out of it. An object that is gone has no id any more: the call fails with `There is not object for passed id`. Objects of other threads are left out, for they may vanish at any moment.

**The tree** (`ListenTreeChanges`) is sent once as a whole, parents before their children, and then as changes. It follows events: children that come and go, windows that are shown, names, texts and states that change. Changes are gathered for 50 ms, because a child is announced while it is still being built, and worked off in slices of 8 ms, so a large tree does not stop the application. Not everything gives an event (the order after `raise()`, an object without a widget that got a new name). For that a slow round goes over the tree, 2 ms of work every 0.25 s. Specter's own windows are never part of it.

**Properties** (`ListenPropertiesChanges`) are looked at 0.1 s after the object got an event, and every 0.5 s otherwise. `html` and `markdown` of a `QTextEdit` with more than 100,000 characters are left out, here and in `GetProperties`: to write them down takes the application a third of a second for two megabytes. `GetProperty` gives them to whoever asks.

**Pictures** (`ListenPreview`) are taken only after something was painted, and sent only when they differ from the last one. This takes at most a fifth of the GUI thread's time.

### Queries

JSON. An object is found when everything fits that the query says. A query that says nothing, `{}`, finds nothing.

| Key | Meaning |
|---|---|
| `type` | Regular expression, searched in the class name |
| `path` | Regular expression, searched in the path from the window to the object |
| `properties` | Names and values that have to be equal. A value is written as it is read (see [Values](#values)); an enum may also be its key, `"Password"`. Of a font, a palette or a class with `Q_GADGET` only the fields count that are there |
| `occurrence` | A number from 1: of all the objects that fit the rest of the query, the one at this place, in the order of the tree |
| `order_index` | The place among the siblings of the same kind; the queries of `GetObjectQuery` have it |

A query that can never find anything is refused with `INVALID_ARGUMENT` and says why: a pattern that is no regular expression, a key that is not in this table, a value of the wrong kind. Without that a check that something is missing would pass for ever because of a typing mistake. The names of properties are not checked, for the next window may have another one.

`GetObjectQuery` gives a query of an object in the form it always had. `occurrence` is only looked at when the query has it.

### Values

Numbers, texts, truth values and lists (`QStringList`, `QList<int>`, …) are what they are. Other types are a struct with the type's name under `type`. What is read can be sent back, as a property or as an argument.

Nothing is changed silently on the way:

- A whole number that a double cannot hold (beyond 2^53) is read as a text, and such a text is taken for a number.
- A number that does not fit is refused: too large, or not whole where a whole one is wanted. So is a text that is no number, date or color. For a truth value `true`/`false`, `yes`/`no` and `1`/`0` are good. Only the coordinates of points and rectangles are rounded.
- A struct whose `type` names nothing that is known is a map, with its `type`. Where the application wants a map it gets all fields as they are.
- What fonts, palettes, size policies and classes with `Q_GADGET` do not say stays as it is.

| Type | Fields |
|---|---|
| `QRect`, `QRectF` | `x`, `y`, `width`, `height` |
| `QPoint`, `QPointF` | `x`, `y` |
| `QSize`, `QSizeF` | `width`, `height` |
| `QLine`, `QLineF` | `x1`, `y1`, `x2`, `y2` |
| `QMargins`, `QMarginsF` | `left`, `top`, `right`, `bottom` |
| `QDate`, `QTime`, `QDateTime` | `iso` |
| `QColor`, `QBrush` | `rgba` (`#ff336699`); a brush also `style` |
| `QFont` | `family`, `size` or `pixel_size`, `bold`, `italic`, `underline`, `strike_out`, `weight` |
| `QPalette` | `active`, `inactive`, `disabled`: each with the colors of the roles, `{"Window": "#ffefefef", …}` |
| `QSizePolicy` | `horizontal`, `vertical` (`Expanding`), `horizontal_stretch`, `vertical_stretch` |
| `QKeySequence`, `QUrl`, `QUuid`, `QLocale`, `QRegularExpression` | `text` |
| Enums and flags | `keys` (`AlignLeft\|AlignTop`) and `value` (33). The keys or the number alone are enough to set one. When both are there, the keys count |
| Objects | `name`, `id` |
| Classes with `Q_GADGET` | their properties |

A type that has no such form is an empty value, also a class with `Q_GADGET` that has no properties.

A method is chosen by its name, the number of its arguments and how well they fit. When the number is wrong, the answer says which ones there are. A result that Qt cannot make a place for, because its type has no default constructor, is left out.

## New calls

A client asks `GetInfo` what the server can do. An older server does not know the call (`UNIMPLEMENTED`). The list is `kCapabilities` in `service/application.cpp`: whoever adds something to the protocol adds a line there.

| Capability | What it stands for |
|---|---|
| `items` | `GetItems`, `FindItem`: the entries of views, combo boxes, tab bars and menus, by their texts |
| `method-results` | `CallMethod` answers with what the method gave. `finished` is false when it was still running after 0.3 s |
| `get-property` | `GetProperty`: one property |
| `object-at`, `bounds` | `ObjectAt`, `GetBounds`: from a point of the screen to the object and back. The marker's windows do not count |
| `grab` | `Grab`: one picture, also of a part |
| `occurrence` | The key of that name in queries |
| `quit` | `Quit`: answers, and then asks the application to end |
| `messages` | `ListenMessages`: what the application reports through `qWarning`, `qCritical` and `qFatal` from then on. Its own message handler still gets everything. When messages come faster than the client reads them, some are left out and a message of the category `specter` says how many |

## Logging

The injected server writes a log file so you can see what it is doing.

| Variable | Meaning | Default |
|---|---|---|
| `SPECTER_LOG_LEVEL` | `error`, `warn`, `info`, `debug` or `trace` | `info` |
| `SPECTER_LOG_DIR` | Directory for `specter-<pid>.log` | system temp directory |
| `SPECTER_LOG_FILE` | Explicit log file path (overrides dir and name) | unset |

Set them in the environment of the *target* process (the app Specter is injected into). The file is capped at 5 MiB; when full it is renamed to `<file>.1` (replacing an older backup) and a new file is started. Logs in the system's temp directory that are older than a week are removed when a server starts there; those in `SPECTER_LOG_DIR` stay. The banner at the top of the file names its own path.

Levels:

- `error` / `warn`: failed calls, unhandled exceptions, startup failures.
- `info`: startup banner, listening address, one line per RPC (call, status, duration, peer), stream opened, recorder and marker start/stop.
- `debug`: searcher results, mouse/keyboard injection (never key codes or typed text), observer start/stop.
- `trace`: payload sizes.

Example line:

```
2026-11-07 13:05:09.042 [INFO ] [specter.rpc] [4312] ObjectService.GetTree ok 3ms peer=ipv4:127.0.0.1:51234
```

Notes:

- Calls are named as in the protocol: service and method.
- Warnings and errors are also forwarded to the host application's normal Qt message output, always from the GUI thread: an application's own message handler often writes into a window. If the log file cannot be opened, a warning is printed there and specter's output falls back to the host's normal Qt output at the configured level.
- A stream is logged as closed when the server finishes it and when the client goes away, also while the stream is idle.

## Recording and replay

`RecorderService` records what a user does in the target application as semantic actions (e.g. "set the spin box to 42") and replays such actions.

### How recording works

Recording is event-driven, as in Squish: the source of truth is what the user did to the GUI, never a widget signal. An application-wide event filter (`EventRecorder`) sees the **spontaneous** input events (mouse, key, wheel, input method, and the window system's close and window-state changes). Events the application sends itself (`sendEvent`, `postEvent`), replayed events (see [How replay works](#how-replay-works)) and Qt's re-deliveries of an ignored event to ancestor widgets are dropped. So a slot, timer, model or `QAction` that changes widgets because of an input is never recorded, only the input is.

- `EventRecorder` turns the events into **gestures**: mouse press..release, key press..release (auto-repeat ignored), a wheel turn, an input-method commit.
- The `ActionTranslator` of the widget family the gesture belongs to (`record/translators/`: button, combo box, spin box / slider / date-time edit, text editors, tab bar / tool box / splitter, menus, item views and headers) reads the widget state **before** the application handles the first event and **after** the gesture is fully processed (once the event loop level the event came in at is current again, so slots and nested modal dialogs the event started are done), and derives one semantic action from the difference. If the state did not change the way the gesture implies, the gesture is recorded as raw input (`record_raw`).
- A translator may record an action as soon as the *before* state names it (a click on a button needs no after state), so a click that opens a modal dialog is recorded before what the user does inside the dialog. Actions are queued in gesture order.
- Typing is one `setText` / `setValue`: consecutive actions on the same widget are coalesced and queued when the focus moves, Return is pressed, something else is recorded, or after 700 ms.
- A widget in a graphics scene (`QGraphicsProxyWidget`) gets its input through the view. Its own step is recorded (`click` on the button in the scene). When the widget makes nothing of the click, it is the view's `clickGraphicsItem` or `dragGraphicsItem`, as when an item is moved by a label on it.
- Never altered or consumed: the filter always returns `false`; failures become `error` events.

### How replay works

`ReplayHandler`s (`record/replays/`, one file for each kind of widget) perform the actions and are independent of recording.

- **Input goes the way of a person's** (`input/window.h`): the handler moves the mouse and clicks at the window, as QtTest does (`qt_handleMouseEvent`, `qt_handleKeyEvent`). So Qt itself moves the focus, closes popups, makes double clicks, runs shortcuts and stops at windows that a dialog blocks, and the application hears the same signals. Where no point can be clicked (covered, scrolled away) the widget's own function does it. Only a build without access to these two functions, and widgets embedded in a graphics scene, get the event directly; the capability `real-input` tells that a build has them.
- **Refused is what a person could not do:** `widget is hidden`, `widget is disabled`, `widget is blocked by the dialog 'Save'`, `action is disabled`, `item is disabled`, ... The client asks again after these words, so they come before anything has been done. Keep them as they are.
- A popup that is in the way is closed first, as a click somewhere else does. The window becomes the active one; if the window system does not allow this within 300 ms, Qt is told that it is.
- The recorder knows replayed input by its time stamps and by `injected::Scope`, so recording and replaying at the same time do not mix.

### Flow

1. `Start(RecorderStartRequest)` installs the recorder. `record_raw` also records raw mouse/keyboard input that no semantic action explains (custom-painted widgets, keys with no effect on a known widget); `mouse_move_sample_ms` throttles recorded mouse moves (0 means the default, 30 ms). Calling `Start` while recording keeps the running session unchanged, including its options. If no `ListenEvents` stream attaches within 15 s of `Start` (for example, the client crashed), the recording stops by itself.
2. `ListenEvents()` streams `RecordedEvent`s (`seq`, `t_ms`, `action`, `object`, `args`, `raw`). It fails with `FAILED_PRECONDITION` if the recorder is not recording. `object.query` is the object query to find the object again (its `type` and `path` are escaped, anchored regular expressions, and its properties are captured when the user action starts, before the application handles it); `object.context` holds readable hints (`type`, `objectName`, `text`, `windowTitle`).
3. `Stop()` stops recording. The open stream first delivers every event still queued, then ends with `OK`. Read the stream to its end before calling `Start` again: a new session discards events still queued from the previous one, and a stream opened on an earlier session ends (`OK`) without reading the new one.
4. `Perform(RecorderPerformRequest)` replays one action on an object (`object_id` from `ObjectService.Find` on the recorded query). The replay runs on the GUI thread, scheduled for the next event-loop turn, and the call returns `RecorderAck`: a replay failure is `ok=false` with an `error` message (gRPC status stays `OK`); an unknown object gives `"object not found"`. The reply is sent when the action returns, so its real result is reported. If the action is still running after about 300 ms inside a nested event loop (it opened a modal dialog with `QDialog::exec`/`QMessageBox`, a file dialog or a `QMenu::exec` menu), the call is answered `ok=true` from inside that loop: **`ok` may mean "started"**, and the client can send its next action (for example, click the dialog's OK button). A failure reported after that point only appears in the log. Every `Perform` is answered exactly once.

The recorder supports a **single consumer**: events are removed from the queue as they are streamed, so a new `ListenEvents` call supersedes the previous one, whose stream ends (`OK`) without reading further events. When a listening client goes away without calling `Stop`, the recording it was reading stops; a superseded or outdated stream never stops a newer recording or listener.

Raw events may be dropped when the queue is full (20000 events); the stream then delivers a `dropped` event (`count`) before the remaining queued events. Semantic events are not dropped, but the queue has a hard bound of 100000 events: if it fills up with no raw event left to drop (the client is not reading), the recorder queues an `error` event (`message` starting with `event buffer overflow`), discards later events and stops the recording. Recorder failures are reported as `error` events (`message`).

### Actions

| Action | Arguments | Recorded from |
|---|---|---|
| `click` | `times` (1 to 1000) when it was more than one: the button repeats while it is held down; `modifiers` when a key was held | button that is not checkable |
| `setChecked` | `checked` | checkable button (check box, radio button, ...), checkable group box; a check box with three states is recorded as `click` |
| `setCurrentIndex` | `index` | tool box; an entry of a combo box or a tab bar whose text is there twice, or is empty; replayed on a `QTabWidget`, too |
| `setValue` | `value`; refused when the widget's range does not have it. A scroll bar goes as far as it can | spin box, double spin box, slider / scroll bar / dial |
| `setDateTime` | `value` (ISO 8601, with milliseconds when there are some); refused outside of the widget's range | date/time edit, also from its calendar |
| `setText` | `text` (`""` plus `masked: true` in a password field) | line edit, text edit, plain text edit, editable combo box; also what a completer fills in |
| `setSelection` | `start`, `length` (0: only the cursor) | what was selected with the keys, and where the cursor was put with them, in a line edit, text edit or plain text edit. Only where the next step needs it: a button that works on the selection does, going on typing does not |
| `pressReturn` | | line edit, editable combo box, spin box, date/time edit |
| `trigger` | `checked` of an action that can be checked: what becomes of it. Replay does nothing when it is so already. Not there for the chosen one of several that was chosen again | `QAction` with an object name in a menu, any entry of a context menu and of a menu bar itself, or triggered by its shortcut |
| `selectItem` | the item, `mode` (`select`, `toggle`, `range`), `extend`; `x`, `y` (see below) | item views (current item); with `item` alone: combo box (also the entry that was current already), tab bar, the day of a `QCalendarWidget` as `2024-02-29`, and an entry without an object name in a menu of a menu bar (`File/Recent/b.txt`, on the menu bar) or of a button (on its menu) |
| `editItem` | the item, `text` | item views (cell edit) |
| `checkItem` | the item, `checked` | item views (check state); a combo box whose entries have check boxes |
| `expandItem`, `collapseItem` | the item | tree views |
| `doubleClickItem` | the item; `x`, `y` | item views; with the date as `item`: `QCalendarWidget` |
| `clickHeader`, `doubleClickHeader` | `orientation` (`horizontal`/`vertical`), `section`, `modifiers` when a key was held | item view headers; a double click is recorded as both, one after the other |
| `resizeSection` | `orientation`, `section`, `size` in pixels | the edge of a section, dragged or double-clicked |
| `moveSection` | `orientation`, `section`, `to` (the place, from 0) | a section that was dragged to another place |
| `clickGraphicsItem`, `doubleClickGraphicsItem` | `type`, `name`, `index` (identify the scene item: `QGraphicsItem::type()`, object name, position among items of that type and name), `x`, `y` (item coordinates), `button`, `modifiers` | `QGraphicsView`; presses on the background stay raw input |
| `dragGraphicsItem` | as above plus `dx`, `dy` (scene displacement) | `QGraphicsView` |
| `dragDrop` | on the source: `item` or `x`, `y`; `target`, and `target_item` or `target_x`, `target_y` | a drag from one widget of the application to another, or inside one |
| `closeTab` | `index` | tab bar |
| `moveTab` | `from`, `to` | tab bar |
| `moveSplitter` | `index`, `position` | splitter |
| `openContextMenu` | `x`, `y` (widget-relative); replay takes `item`, `column` of a view or a tab bar instead | any widget |
| `setWindowState` | `state` (`normal`/`minimized`/`maximized`/`fullscreen`) | top-level windows |
| `closeWindow` | | top-level windows; recorded only for a close requested through the window system (title bar, Alt+F4) |

**The item** is named in one or both of these ways; with `item`, replay looks at nothing else:

- `item`: the texts that lead to its row, `Fruit/Apple`, with `\/` for a slash inside a text, and `column`: the text of a header or a number (the number, when several columns have the same header). Directly before a slash two backslashes stand for one: `C:\\/Users` is `Users` below `C:\`. Everywhere else a backslash is an ordinary character. Recorded only when the texts lead to exactly this item. `search/items.h` has the rules.
- `row`, `column`, `parent`: numbers from 0. `parent` is the path of the parent index as `row:column` segments joined by `/`, empty at the top.

`selectItem` with `item` (or `row`) also chooses an entry of a combo box, a tab, and an entry of a menu or a menu bar (`File/Open`), also where the application only fills the menu when it opens. `mode` stands for the click: `select` is a plain one, `toggle` one with Ctrl, `range` one with Shift. `extend: true` is the older word: select this one, too. `x` and `y` are the place in the cell, from its corner. They are recorded where the application paints the cells with a delegate of its own, as there may be a button in it; when that place cannot be reached, the replay clicks the middle.

**`dragDrop`** is a real drag: the mouse goes from the source to the target, and the window system tells the widgets below it. In a recording `target` is a query, in `Perform` it is the id of the object. Without an item and a point it is the middle of the widget. `modifiers` (`ctrl`: copy) is taken by the replay but not recorded. On Windows the system follows the real mouse and the real keys, so the replay takes them for about a second: the application's window has to be visible and in front, and a hand on the mouse disturbs it.

Raw actions (recorded with `raw=true` when `record_raw` is set):

| Action | Arguments |
|---|---|
| `mousePress`, `mouseRelease`, `mouseDoubleClick`, `mouseMove` | `x`, `y`, `button` (`left`/`right`/`middle`/`back`/`forward`), `modifiers` (e.g. `ctrl+shift`) |
| `wheel` | `x`, `y`, `dx`, `dy`, `modifiers`; replayed turn by turn, 120 at once |
| `keyPress`, `keyRelease` | `key` (Qt key code), `modifiers`, `text`; `times` when a key that was held down came more than once, on the press only |

Raw input is recorded for a gesture no translator turned into an action: input on custom-painted widgets, and input on a known widget that changed nothing the translator reads (Delete handled in a table's `keyPressEvent`, Esc in a line edit, Ctrl+F handled by a text edit). The keys of a `QShortcut` are raw input, because nobody can see it as an object.

Keys that are part of using a widget are not raw input: the cursor and page keys, the standard editing shortcuts (select all, copy, paste, undo, word/line deletion) and printable text in text fields; the cursor and page keys, the letters of a search, Tab, `+` and `-` in item views; everything done inside an open cell editor; menu navigation; a click that only opens a combo box popup or a menu. They are recorded all the same when the widget should have shown something of the key and did not, because the application took it: Down in a search field that goes to the results, a letter or the space bar that marks the row of a list, Backspace in an empty field. End at the end of the text changes nothing either, and is not recorded.

What an input method writes (Chinese, accents, emojis) into a widget that only gets raw input is recorded as a raw `typeText`, once it is chosen.

Two keys in text fields are recorded as `keyClick` although the text changed. Return (or Ctrl+Return) that empties a text edit and Esc that clears a search field are steps of their own, after the `setText` with what was typed before. Copy and cut come after the `setSelection` with what they took, as something may paste it later.

A click on a disabled widget is not recorded, unless Qt passes it on to a widget that the application wrote itself: then it is a click on that one. The wheel over it belongs to what is around it.

What is there only for a while comes with the step that brings it up. A widget inside a menu (a box for the zoom) is used after the `selectItem` or the `click` that opens the menu. A button that came up as the mouse went over a row is clicked after a `mouseMove` to that place. Other moves of the mouse without a button are not recorded.

A click into a text field or a spin box that only puts the focus there is recorded only when the next step is not the text, the value or another click in the same field.

What is typed into a field that hides it (`masked: true`) is never recorded, not even raw: a `QLineEdit` whose echo mode is not `Normal`, also in a combo box, in the editor of a cell and in a graphics scene, and any widget with the input method hint `Qt::ImhHiddenText`. Such a widget of the application's own gives one `typeText` without a text. Keys without a character (Esc, F-keys) are recorded.

A right click that asks for a context menu is recorded as `openContextMenu`. In an item view the right click first selects the item it is on, so it is recorded as `selectItem` followed by `openContextMenu` (nothing is recorded for the click if the item was already selected, which keeps a multi-selection). When another item lies at that point in the replay, the menu is opened at the one that was selected.

Queries in a recording find exactly one object. When nothing else tells two apart, the query gets the key `occurrence` (see [Queries](#queries)).

Replay-only actions, produced when the client normalises raw sequences:

| Action | Arguments |
|---|---|
| `mouseClick` | `x`, `y`, `button`, `modifiers` |
| `drag` | `x1`, `y1`, `x2`, `y2`, `button`, `modifiers`, `steps` (1 to 1000, default 10) |
| `keyClick` | `key`, `modifiers`, `text`, `times` (1 to 1000, default 1) |
| `typeText` | `text` (at most 10000 characters) |

`Perform` requests are not trusted: a `drag` with `steps` outside 1 to 1000 (checked before any integer conversion, so `1e20` or `NaN` are rejected too), with `times` outside the same range, or a longer `typeText` fails (`ok=false`) without sending any input. A request may have up to 64 MB, as the text of a long document is one. A replay that throws a C++ exception fails with "replay threw an exception" instead of leaving the client waiting.

### Known limitations

- Rich text in a `QTextEdit` is recorded and replayed as plain text.
- Window-state changes and closes are recorded only when the window system reports them (spontaneous events); a window the application shows maximized, closes (`QDialog::accept`, an action calling `close()`) or hides itself is not recorded: replaying the click, key or trigger that caused it does the same. A close with no recorded cause (timers, network) is not recorded.
- Specter's own widgets (`specter::` classes, e.g. the marker overlay) are ignored.
- A password field stays masked for the rest of the recording once it was seen hiding its text: when the recording began, when the field was shown, or when something was typed into it. So "show password" does not unmask it. A field that showed its text at all these moments is recorded as any other.
- Lone modifier keys (pressing and releasing only Ctrl, Shift, ...) are not recorded.
- The client makes one `drag` of a press, all the moves and the release. Replay goes straight from its start to its end: a line drawn by hand, a signature for example, becomes a straight one.
- The dialogs of the system (files, colours, fonts) are no widgets. The server lets Qt show its own instead, unless `SPECTER_NATIVE_DIALOGS` says otherwise; a dialog that the application opens without Qt stays out of reach.
- Replay clicks where the person may have used a key. So the focus moves there first, and a view tells `clicked` for an item that was chosen with the arrow keys or the right button.
- In a view, Ctrl+Shift+click and Ctrl with the arrow keys are recorded as raw input.
- What was chosen from a completer is recorded as the text that came out, so `QCompleter::activated` is not told again.
- Drag and drop: a drop that comes from another program is not recorded. Replay needs a window system that can drag: not Qt's `offscreen` platform, and not Wayland, which starts a drag only for a real click. On Windows the real mouse is moved and pressed, so the window has to be visible and nobody may touch the mouse meanwhile.
- Per-row item delegates are not special: a cell edit is read from the model when the editor closes.
- When a replayed action opens a modal dialog or menu, `Perform` answers `ok=true` ("started") before the action finished; a later failure of that action only appears in the log.
- Recorded queries include the `text` of buttons and actions (captured before the application reacts), so labels that change on their own (counters, timestamps, translations) make recorded queries stale; edit those queries in the generated `names.py`.
- A gesture that started inside a nested event loop opened by an earlier one (a modal dialog) is recorded after the action that opened it. A press whose release never comes is ended by the next gesture; a key still held when recording stops is recorded as a press only.
- Parentless windows with the same `objectName` and class are told apart only by `order_index`, which follows the order in which Specter first saw them (visible first, then by title, if first seen together). It stays the same while they live, but in a new process it is only reproducible if the windows are created and titled the same way.

## Tests

Qt Test unit tests link the real `specter` library and run headless (off by default, enable with `SPECTER_BUILD_TESTS`). Sources live in `tests/<module>/<name>_tests.cpp` (one executable each, `specter_<module>_<name>_tests`); the record tests share `tests/record/fixture.h`, and `tests/person.h` has the mouse and the keyboard of a person:

| Test | Source | Covers |
|---|---|---|
| `specter_log_tests` | `log/` | log levels, file output, rotation, host forwarding, other message handlers in the application |
| `specter_search_tests` | `search/` | `ObjectQuery`, `ObjectId`, search strategies, `Searcher` |
| `specter_search_items_tests` | `search/` | items of views, combo boxes, tab bars and menus, by their texts |
| `specter_observe_tree_tests` | `observe/` | the tree of objects: what changes it, in which order, and that it agrees with a fresh look |
| `specter_server_server_tests` | `server/` | a server with a client beside it: calls inside dialogs, the watchdog, exceptions, streams, the end while the GUI thread hangs |
| `specter_server_calls_tests` | `server/` | the calls of the protocol, one by one |
| `specter_server_value_tests` | `server/` | Qt's values to the protocol and back |
| `specter_server_start_tests` | `server/` | the library in another process (`start_app.cpp`): when it is loaded, the port, every way an application may end |
| `specter_input_tests` | `input/` | mouse and keyboard at the window: focus, popups, double clicks, shortcuts, dialogs that block, and that replayed input is known as such |
| `specter_record_bus_tests` | `record/` | `EventBus` ordering, capacity, `dropped` marker, overflow limit |
| `specter_record_consumer_tests` | `record/` | `ListenEvents` consumer sessions (drain, restart, superseding, drop), recorder session control (listener grace period, queue overflow) |
| `specter_record_wire_tests` | `record/` | RPC wire conversions (`RecordedEvent` to JSON, `Perform` requests) |
| `specter_record_resolver_tests` | `record/` | recorded queries find exactly one object at replay time (self-renaming/hiding/disabling triggers, menus, menu bars, mnemonics, slots running nested dialogs, top-level order) |
| `specter_record_replayer_tests` | `record/` | RPC replay dispatch and failure reporting; what is refused and in which words; items by their texts; widgets that their own signal deletes |
| `specter_record_raw_tests` | `record/` | raw mouse/wheel recording and replay (`RawFallback`), application-synthesised input is not recorded |
| `specter_record_raw_keys_tests` | `record/` | raw key recording: keys on known widgets without a semantic effect, password fields, modal dialogs, auto-repeat; key replay |
| `specter_record_translator_tests` | `record/` | the event-driven recorder: one action per gesture for every widget family (buttons, combo/spin/slider/date, text, tabs, tool box, splitter, menus, shortcuts, context menu, window events, item views and cell editing), and nothing recorded for slot / timer / model / `sendEvent` side effects |
| `specter_record_roundtrip_tests` | `record/` | for every widget and action: what a person does is recorded, replayed in a new window, and the signals and the state in the end are compared (`roundtrip.h`) |
| `specter_record_drag_tests` | `record/` | the same for drag and drop. Skipped on the `offscreen` platform; where there is `xvfb-run`, CTest runs it once more with a real X server |

The tests of `server/` speak the protocol, so they are built from the library's own objects instead of being linked to it. The library does nothing in a test by itself: CTest sets `SPECTER_SERVER_PORT=0`.

```
cmake --preset debug && cmake --build --preset debug && ctest --preset debug
```
