# Mirrors specter::actions in server/modules/include/specter/record/event.h.
# action -> primary argument emitted positionally in generated scripts (None: keywords only).
KNOWN_ACTIONS: dict[str, str | None] = {
    "click": None,
    "setChecked": "checked",
    "setCurrentIndex": "index",
    "setValue": "value",
    "setText": "text",
    "setSelection": "start",
    "setDateTime": "value",
    "pressReturn": None,
    "trigger": None,
    "selectItem": None,
    "editItem": None,
    "checkItem": None,
    "expandItem": None,
    "collapseItem": None,
    "doubleClickItem": None,
    "clickHeader": None,
    "doubleClickHeader": None,
    "resizeSection": None,
    "moveSection": None,
    "clickGraphicsItem": None,
    "doubleClickGraphicsItem": None,
    "dragGraphicsItem": None,
    "closeTab": "index",
    "moveTab": None,
    "moveSplitter": None,
    "dragDrop": None,
    "openContextMenu": None,
    "setWindowState": "state",
    "closeWindow": None,
    "mousePress": None,
    "mouseRelease": None,
    "mouseMove": None,
    "mouseDoubleClick": None,
    "mouseClick": None,
    "drag": None,
    "wheel": None,
    "keyPress": None,
    "keyRelease": None,
    "keyClick": None,
    "typeText": "text",
}
# About one entry of a view. An entry is given by `item` (its texts), or by `row` and `parent`.
ITEM_ACTIONS = ("selectItem", "editItem", "checkItem", "expandItem", "collapseItem", "doubleClickItem")
META_ACTIONS = ("error", "dropped")
# What a person adds to a recording in Specter, with the arguments emitted positionally, in this order
# (others follow with their names).
CHECK_ACTIONS: dict[str, tuple[str, ...]] = {
    "checkProperty": ("name", "expected"),
    "checkExists": (),
    "checkMissing": (),
    "checkCell": ("row", "column", "expected"),
    "checkTable": ("expected",),
    "checkPicture": ("name",),
}
# What only a program does: setting a property and calling a method. An assistant's steps may have them.
PROGRAM_ACTIONS = ("setProperty", "callMethod")
NOTE_ACTIONS = ("comment", "screenshot")  # these have no object
