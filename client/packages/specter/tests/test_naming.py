import keyword

from specter.record.model import Event, ObjectRef
from specter.record.naming import assign_names


def obj(query, type_, name="", text=""):
    return ObjectRef(query, {"type": type_, "objectName": name, "text": text})


def ev(o):
    return Event(1, 1, "click", o, {}, False)


def names(*objs):
    return list(assign_names([ev(o) for o in objs]).values())


def test_object_name_is_used_verbatim():
    assert names(obj("q1", "QPushButton", name="okButton")) == ["okButton"]


def test_text_plus_type_suffix_when_unnamed():
    assert names(obj("q1", "QPushButton", text="Save As...")) == ["saveAsButton"]
    assert names(obj("q1", "QCheckBox", text="Enable")) == ["enableCheckBox"]


def test_all_caps_first_word_is_lowercased():
    assert names(obj("q1", "QPushButton", text="OK")) == ["okButton"]


def test_falls_back_to_type_name():
    assert names(obj("q1", "QTableView")) == ["tableView"]


def test_collisions_get_numeric_suffix():
    assert names(obj("q1", "QPushButton", text="OK"), obj("q2", "QPushButton", text="OK")) == [
        "okButton", "okButton2"]


def test_same_query_gets_one_name():
    mapping = assign_names([ev(obj("q1", "QPushButton", name="a")), ev(obj("q1", "QPushButton", name="a"))])
    assert mapping == {"q1": "a"}


def test_keywords_and_digits_are_made_valid():
    out = names(obj("q1", "QPushButton", name="class"), obj("q2", "QPushButton", name="1st"))
    assert out == ["class_", "_1st"]
    assert all(n.isidentifier() and not keyword.iskeyword(n) for n in out)


def test_odd_characters_are_stripped():
    assert names(obj("q1", "QLabel", name="my-label.v2")) == ["myLabelV2"]


def test_object_name_collides_with_generated_name():
    out = names(obj("q1", "QPushButton", name="okButton"), obj("q2", "QPushButton", text="OK"))
    assert out == ["okButton", "okButton2"]


def test_meta_events_are_ignored():
    meta = Event(1, 1, "dropped", ObjectRef("", {}), {"count": 3}, False)
    assert assign_names([meta]) == {}


def test_qt_internal_object_names_fall_through_to_text_then_type():
    assert names(obj("q1", "QPushButton", name="qt_foo", text="Go")) == ["goButton"]
    assert names(obj("q1", "QLineEdit", name="qt_spinbox_lineedit")) == ["lineEdit"]
    assert names(obj("q1", "QTabBar", name="qt_tabwidget_tabbar")) == ["tabBar"]
    assert names(obj("q1", "QWidget", name="qt_scrollarea_viewport")) == ["widget"]
    assert names(obj("q1", "QWidget", name="_q_foo")) == ["widget"]


def test_non_ascii_is_stripped_to_ascii():
    out = names(obj("q1", "QLabel", name="größe"), obj("q2", "QPushButton", text="Speichern…"))
    assert out == ["grE", "speichernButton"]


def test_fully_non_ascii_falls_back():
    assert names(obj("q1", "QPushButton", name="日本語", text="保存")) == ["pushButton"]
    assert names(obj("q1", "QTableView", name="日本語", text="保存")) == ["tableView"]


def test_empty_after_stripping_falls_back():
    assert names(obj("q1", "QPushButton", name="---", text="...")) == ["pushButton"]
    assert names(obj("q1", "QTableView", name="---", text="...")) == ["tableView"]
    assert names(obj("q1", "", name="", text="")) == ["object"]


def test_long_text_is_truncated():
    out = names(obj("q1", "QLabel", text="word " * 40))
    assert len(out[0]) <= 40 + len("Label")
    assert out[0].endswith("Label") and out[0].isidentifier()


def test_reserved_helper_names_are_suffixed():
    out = names(obj("q1", "QWidget", name="m"), obj("q2", "QWidget", name="main"),
                obj("q3", "QWidget", name="perform"), obj("q4", "QWidget", name="self"))
    assert out == ["m2", "main2", "perform2", "self2"]


def test_first_use_order_and_determinism():
    events = [ev(obj("b", "QLabel", name="x")), ev(obj("a", "QLabel", name="y")), ev(obj("b", "QLabel", name="x"))]
    first = assign_names(events)
    assert list(first) == ["b", "a"]
    assert assign_names(events) == first


def test_error_events_are_ignored():
    e = Event(1, 1, "error", obj("q1", "QLabel", name="x"), {}, False)
    assert assign_names([e]) == {}
