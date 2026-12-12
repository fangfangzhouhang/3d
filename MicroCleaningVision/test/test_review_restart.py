"""A kiosk review is durable even before the next operator action."""
from demo.web_bridge import Bridge
from test_scan_workflow import answer_until_idle, send


def test_exclusion_survives_immediate_mock_restart(tmp_path):
    def start():
        return Bridge(tmp_path / "mock", mode="mock", config_path=tmp_path / "kiosk.json", tick=.01)

    bridge = start()
    try:
        send(bridge, "camera.open")
        send(bridge, "detect")
        initial, _ = answer_until_idle(bridge)
        first = initial["targets"][0]
        assert first["included"]
        send(bridge, "target.review", {"id": first["id"], "included": False})
    finally:
        bridge.close()
    reopened = start()
    try:
        state = reopened.snapshot()
        assert state["phase"] == "review"
        assert state["targets"][0]["id"] == first["id"]
        assert state["targets"][0]["included"] is False
        assert state["targets"][0]["approved"] is False
        assert not state["armed"] and not state["confirmation"]
    finally:
        reopened.close()
