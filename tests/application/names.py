"""The objects of the shop, as they stand in an object map."""


def named(name: str) -> str:
    return '{"properties":{"objectName":"%s"}}' % name


def button(text: str, **more: int) -> str:
    return '{"type":"^QPushButton$","properties":{"text":"%s"}%s}' % (text, "".join(f',"{k}":{v}' for k, v in more.items()))


name, age, role, add, remove = map(named, ("nameEdit", "ageSpin", "roleCombo", "addButton", "removeButton"))
customers, state, tabs = map(named, ("customerTable", "stateLabel", "tabs"))
stock, big = named("stockTree"), named("bigTable")
shelf, basket = named("shelfList"), named("basketList")
offer, offer_box = named("offerButton"), named("offerBox")
