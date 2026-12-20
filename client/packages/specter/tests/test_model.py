from specter.record.model import Event, ObjectRef, Recording


def test_recording_json_round_trip():
    rec = Recording(
        events=[
            Event(1, 10, "setValue", ObjectRef('{"type":"QSpinBox"}', {"objectName": "age"}), {"value": 42}, False),
            Event(2, 20, "mousePress", ObjectRef("{}", {}), {"x": 1, "y": 2, "button": "left", "modifiers": ""}, True),
        ],
        meta={"app": "demo"},
    )
    again = Recording.from_json(rec.to_json())
    assert again == rec


def test_recording_json_round_trip_nested_values():
    rec = Recording(
        events=[Event(1, 1, "setValue", ObjectRef("{}", {}), {"f": 1.5, "l": [1, [2, "a"], {"k": None}], "d": {"n": None}}, False)]
    )
    assert Recording.from_json(rec.to_json()) == rec
