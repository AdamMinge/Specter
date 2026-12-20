import copy

from specter.record.model import Event, ObjectRef
from specter.record.normalise import normalise

CANVAS = ObjectRef('{"type":"QWidget","path":"w/canvas"}', {"objectName": "canvas"})
OTHER = ObjectRef('{"type":"QWidget","path":"w/other"}', {"objectName": "other"})
EDIT = ObjectRef('{"type":"QLineEdit"}', {"objectName": "name"})
SPIN = ObjectRef('{"type":"QSpinBox"}', {"objectName": "age"})
EDIT2 = ObjectRef('{"type":"QLineEdit","n":2}', {})


def ev(seq, action, obj, raw=False, **args):
    return Event(seq, seq * 10, action, obj, args, raw)


def press(seq, x, y, b="left", obj=CANVAS):
    return ev(seq, "mousePress", obj, True, x=x, y=y, button=b, modifiers="")


def release(seq, x, y, b="left", obj=CANVAS):
    return ev(seq, "mouseRelease", obj, True, x=x, y=y, button=b, modifiers="")


def move(seq, x, y, b="left", obj=CANVAS):
    return ev(seq, "mouseMove", obj, True, x=x, y=y, button=b, modifiers="")


def dbl(seq, x, y, b="left", obj=CANVAS):
    return ev(seq, "mouseDoubleClick", obj, True, x=x, y=y, button=b, modifiers="")


def key(seq, action, k, text="", mods="", obj=EDIT):
    return ev(seq, action, obj, True, key=k, modifiers=mods, text=text)


def meta(seq):
    return ev(seq, "dropped", ObjectRef("", {}), count=5)


def acts(events):
    return [e.action for e in events]


# ---- brief tests ----

def test_press_release_same_spot_becomes_mouse_click():
    out = normalise([press(1, 10, 10), release(2, 11, 10)])
    assert [e.action for e in out] == ["mouseClick"]
    assert out[0].args == {"x": 10, "y": 10, "button": "left", "modifiers": ""}


def test_press_moves_release_becomes_drag():
    moves = [ev(2, "mouseMove", CANVAS, True, x=30, y=10, button="left", modifiers="")]
    out = normalise([press(1, 10, 10), *moves, release(3, 90, 40)])
    assert [e.action for e in out] == ["drag"]
    assert out[0].args == {"x1": 10, "y1": 10, "x2": 90, "y2": 40, "button": "left", "modifiers": ""}


def test_double_click_collapses_to_one_event():
    out = normalise([
        press(1, 5, 5), release(2, 5, 5),
        ev(3, "mouseDoubleClick", CANVAS, True, x=5, y=5, button="left", modifiers=""),
        release(4, 5, 5),
    ])
    assert [e.action for e in out] == ["mouseDoubleClick"]


def test_typed_characters_merge_into_type_text_and_drop_shift():
    out = normalise([
        key(1, "keyPress", 0x01000020),                       # Shift press (dropped)
        key(2, "keyPress", 0x41, "A", "shift"), key(3, "keyRelease", 0x41, "A", "shift"),
        key(4, "keyRelease", 0x01000020),                     # Shift release (dropped)
        key(5, "keyPress", 0x62, "b"), key(6, "keyRelease", 0x62, "b"),
    ])
    assert [e.action for e in out] == ["typeText"]
    assert out[0].args == {"text": "Ab"}


def test_a_key_that_is_held_down_writes_its_letter_as_often_as_it_came():
    held = {"times": 3}
    out = normalise([
        key(1, "keyPress", 0x61, "a"), key(2, "keyRelease", 0x61, "a"),
        ev(3, "keyPress", EDIT, True, key=0x62, text="b", modifiers="", **held), key(4, "keyRelease", 0x62, "b"),
        ev(5, "keyPress", EDIT, True, key=0x01000014, text="", modifiers="", **held), key(6, "keyRelease", 0x01000014),
        ev(7, "keyPress", EDIT, True, key=0x01000014, text="", modifiers="", **held),
    ])
    assert [e.action for e in out] == ["typeText", "keyClick", "keyPress"]
    assert out[0].args == {"text": "abbb"}
    assert out[1].args["times"] == 3
    assert "times" not in out[2].args


def test_what_an_input_method_writes_goes_on_with_the_letters():
    out = normalise([
        ev(1, "typeText", CANVAS, True, text="日本"), ev(2, "typeText", CANVAS, True, text="語"),
        key(3, "keyPress", 0x61, "a", obj=CANVAS), key(4, "keyRelease", 0x61, "a", obj=CANVAS),
    ])
    assert [(e.action, e.args) for e in out] == [("typeText", {"text": "日本語a"})]


def test_overlapping_keys_still_pair_by_key_code():
    out = normalise([
        key(1, "keyPress", 0x61, "a"), key(2, "keyPress", 0x62, "b"),
        key(3, "keyRelease", 0x61, "a"), key(4, "keyRelease", 0x62, "b"),
    ])
    assert out[0].action == "typeText" and out[0].args["text"] == "ab"


def test_ctrl_key_is_not_merged_into_text():
    out = normalise([
        key(1, "keyPress", 0x53, "s", "ctrl"), key(2, "keyRelease", 0x53, "s", "ctrl"),
    ])
    assert [e.action for e in out] == ["keyClick"]
    assert out[0].args["modifiers"] == "ctrl"


def test_unmatched_key_press_is_kept_and_orphan_release_dropped():
    out = normalise([key(1, "keyPress", 0x44, "d"), key(2, "keyRelease", 0x45, "e")])
    assert [e.action for e in out] == ["keyPress"]


def test_wheel_events_sum():
    def w(s, dy):
        return ev(s, "wheel", CANVAS, True, x=1, y=1, dx=0, dy=dy, modifiers="")

    out = normalise([w(1, 120), w(2, 60), w(3, -60), w(4, -120)])
    assert [e.args["dy"] for e in out] == [180, -180]  # there and back again are two steps


def test_consecutive_value_changes_on_same_object_keep_last():
    out = normalise([ev(1, "setValue", SPIN, value=1), ev(2, "setValue", SPIN, value=2),
                     ev(3, "setValue", SPIN, value=3)])
    assert len(out) == 1 and out[0].args["value"] == 3 and out[0].seq == 3


def test_value_changes_on_different_objects_are_not_merged():
    out = normalise([ev(1, "setText", EDIT, text="a"), ev(2, "setValue", SPIN, value=1),
                     ev(3, "setText", EDIT, text="ab")])
    assert len(out) == 3


def test_meta_events_break_merges_and_survive():
    out = normalise([ev(1, "setValue", SPIN, value=1), ev(2, "dropped", ObjectRef("", {}), count=5),
                     ev(3, "setValue", SPIN, value=2)])
    assert [e.action for e in out] == ["setValue", "dropped", "setValue"]


def test_input_list_is_not_mutated():
    src = [ev(1, "setValue", SPIN, value=1), ev(2, "setValue", SPIN, value=2)]
    normalise(src)
    assert len(src) == 2


# ---- edge cases beyond the brief ----

def test_far_release_without_moves_is_drag():
    assert acts(normalise([press(1, 0, 0), release(2, 50, 0)])) == ["drag"]


def test_modifier_combo_is_preserved_on_click():
    p = ev(1, "mousePress", CANVAS, True, x=1, y=1, button="left", modifiers="ctrl+shift")
    r = ev(2, "mouseRelease", CANVAS, True, x=1, y=1, button="left", modifiers="ctrl+shift")
    assert normalise([p, r])[0].args["modifiers"] == "ctrl+shift"


def test_release_on_different_object_does_not_pair():
    out = normalise([press(1, 1, 1), release(2, 1, 1, obj=OTHER)])
    assert acts(out) == ["mousePress", "mouseRelease"]


def test_release_of_different_button_does_not_pair():
    out = normalise([press(1, 1, 1), release(2, 1, 1, b="right")])
    assert acts(out) == ["mousePress", "mouseRelease"]


def test_moves_on_different_object_break_the_drag():
    out = normalise([press(1, 1, 1), move(2, 5, 5, obj=OTHER), release(3, 9, 9)])
    assert acts(out) == ["mousePress", "mouseMove", "mouseRelease"]


def test_semantic_event_between_press_and_release_prevents_pairing():
    out = normalise([press(1, 1, 1), ev(2, "setText", EDIT, text="x"), release(3, 1, 1)])
    assert acts(out) == ["mousePress", "setText", "mouseRelease"]


def test_meta_event_between_press_and_release_prevents_pairing():
    out = normalise([press(1, 1, 1), meta(2), release(3, 1, 1)])
    assert acts(out) == ["mousePress", "dropped", "mouseRelease"]


def test_two_separate_clicks_stay_two_clicks():
    out = normalise([press(1, 1, 1), release(2, 1, 1), press(3, 1, 1), release(4, 1, 1)])
    assert acts(out) == ["mouseClick", "mouseClick"]


def test_double_click_without_final_release_keeps_click_and_raw_double():
    out = normalise([press(1, 5, 5), release(2, 5, 5), dbl(3, 5, 5)])
    assert acts(out) == ["mouseClick", "mouseDoubleClick"]
    assert out[1].raw is True


def test_double_click_on_other_object_is_not_collapsed():
    out = normalise([press(1, 5, 5), release(2, 5, 5),
                     dbl(3, 5, 5, obj=OTHER), release(4, 5, 5, obj=OTHER)])
    assert acts(out) == ["mouseClick", "mouseDoubleClick", "mouseRelease"]


def test_double_click_with_different_button_is_not_collapsed():
    out = normalise([press(1, 5, 5), release(2, 5, 5), dbl(3, 5, 5, b="right"), release(4, 5, 5, b="right")])
    assert acts(out) == ["mouseClick", "mouseDoubleClick", "mouseRelease"]


def test_double_click_then_meta_before_release_is_not_collapsed():
    out = normalise([press(1, 5, 5), release(2, 5, 5), dbl(3, 5, 5), meta(4), release(5, 5, 5)])
    assert acts(out) == ["mouseClick", "mouseDoubleClick", "dropped", "mouseRelease"]


def test_double_click_keeps_first_press_seq():
    out = normalise([press(1, 5, 5), release(2, 5, 5), dbl(3, 5, 5), release(4, 5, 5)])
    assert out[0].seq == 1


def test_key_press_does_not_pair_across_semantic_event():
    out = normalise([key(1, "keyPress", 0x61, "a"), ev(2, "setText", EDIT, text="x"),
                     key(3, "keyRelease", 0x61, "a")])
    assert acts(out) == ["keyPress", "setText"]


def test_key_press_does_not_pair_across_meta_event():
    out = normalise([key(1, "keyPress", 0x61, "a"), meta(2), key(3, "keyRelease", 0x61, "a")])
    assert acts(out) == ["keyPress", "dropped"]


def test_key_release_on_different_object_does_not_pair():
    out = normalise([key(1, "keyPress", 0x61, "a"), key(2, "keyRelease", 0x61, "a", obj=EDIT2)])
    assert acts(out) == ["keyPress"]


def test_type_text_does_not_merge_across_objects_or_meta():
    out = normalise([
        key(1, "keyPress", 0x61, "a"), key(2, "keyRelease", 0x61, "a"),
        key(3, "keyPress", 0x62, "b", obj=EDIT2), key(4, "keyRelease", 0x62, "b", obj=EDIT2),
        meta(5),
        key(6, "keyPress", 0x63, "c", obj=EDIT2), key(7, "keyRelease", 0x63, "c", obj=EDIT2),
    ])
    assert acts(out) == ["typeText", "typeText", "dropped", "typeText"]
    assert [e.args["text"] for e in out if e.action == "typeText"] == ["a", "b", "c"]


def test_ctrl_shift_combo_not_merged():
    out = normalise([key(1, "keyPress", 0x41, "A", "ctrl+shift"),
                     key(2, "keyRelease", 0x41, "A", "ctrl+shift")])
    assert acts(out) == ["keyClick"]


def test_type_text_not_merged_into_semantic_type_text():
    sem = ev(1, "typeText", EDIT, False, text="hi")
    out = normalise([sem, key(2, "keyPress", 0x61, "a"), key(3, "keyRelease", 0x61, "a")])
    assert [e.args["text"] for e in out] == ["hi", "a"]


def test_wheel_breaks_on_meta_object_and_modifiers():
    def w(s, obj=CANVAS, mods=""):
        return ev(s, "wheel", obj, True, x=1, y=1, dx=0, dy=120, modifiers=mods)
    out = normalise([w(1), meta(2), w(3), w(4, OTHER), w(5, OTHER, "ctrl")])
    assert acts(out) == ["wheel", "dropped", "wheel", "wheel", "wheel"]


def test_value_run_keeps_last_seq_and_does_not_cross_actions():
    out = normalise([ev(1, "setText", EDIT, text="a"), ev(2, "setText", EDIT, text="ab"),
                     ev(3, "setDateTime", EDIT, value="x")])
    assert [(e.action, e.seq) for e in out] == [("setText", 2), ("setDateTime", 3)]


def test_output_does_not_mutate_or_share_input_events():
    def w(s, dy):
        return ev(s, "wheel", CANVAS, True, x=1, y=1, dx=0, dy=dy, modifiers="")
    src = [w(1, 120), w(2, 120), press(3, 1, 1), release(4, 1, 1),
           key(5, "keyPress", 0x61, "a"), key(6, "keyRelease", 0x61, "a"),
           key(7, "keyPress", 0x62, "b"), key(8, "keyRelease", 0x62, "b"),
           ev(9, "setValue", SPIN, value=1)]
    before = copy.deepcopy(src)
    out = normalise(src)
    assert src == before
    for o in out:
        for s in src:
            assert o.args is not s.args
    out[-1].args["value"] = 99
    assert src[-1].args["value"] == 1


def _click(seq, k, text, obj=EDIT):
    return [key(seq, "keyPress", k, text, obj=obj), key(seq + 1, "keyRelease", k, text, obj=obj)]


def test_control_character_keys_are_not_merged_into_type_text():
    for k, text in [(0x01000004, chr(13)), (0x01000001, chr(9)), (0x01000003, chr(8)),
                    (0x01000000, chr(27)), (0x01000007, chr(127))]:
        out = normalise([*_click(1, 0x61, "a"), *_click(3, k, text), *_click(5, 0x62, "b")])
        assert acts(out) == ["typeText", "keyClick", "typeText"], k
        assert out[1].args["key"] == k and out[1].args["text"] == text
        assert out[0].args["text"] == "a" and out[2].args["text"] == "b"


def test_space_is_mergeable_and_arrow_key_splits_type_text():
    out = normalise([*_click(1, 0x61, "a"), *_click(3, 0x20, " "), *_click(5, 0x62, "b")])
    assert [e.args["text"] for e in out] == ["a b"]
    out = normalise([*_click(1, 0x61, "a"), *_click(3, 0x01000012, ""), *_click(5, 0x62, "b")])
    assert acts(out) == ["typeText", "keyClick", "typeText"]


def test_jittery_click_is_still_a_click():
    out = normalise([press(1, 10, 10), move(2, 11, 10), release(3, 10, 11)])
    assert acts(out) == ["mouseClick"]


def test_move_far_then_release_at_press_spot_is_drag():
    out = normalise([press(1, 10, 10), move(2, 60, 60), release(3, 10, 10)])
    assert acts(out) == ["drag"]


def test_right_button_click():
    out = normalise([press(1, 4, 4, "right"), release(2, 4, 4, "right")])
    assert acts(out) == ["mouseClick"] and out[0].args["button"] == "right"


def test_orphan_release_before_press_stays():
    out = normalise([release(1, 1, 1), press(2, 1, 1), release(3, 1, 1)])
    assert acts(out) == ["mouseRelease", "mouseClick"]


def test_press_at_end_of_list_stays_raw():
    assert acts(normalise([press(1, 1, 1)])) == ["mousePress"]
    assert acts(normalise([press(1, 1, 1), move(2, 5, 5)])) == ["mousePress", "mouseMove"]


def test_masked_set_text_run_merges_and_stays_masked():
    events = [ev(1, "setText", EDIT, text="", masked=True),
              ev(2, "setText", EDIT, text="", masked=True)]
    out = normalise(events)
    assert len(out) == 1
    assert out[0].seq == 2
    assert out[0].args == {"text": "", "masked": True}
