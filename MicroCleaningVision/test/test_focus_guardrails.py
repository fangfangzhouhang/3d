"""Reproductions of the absolute window and failed-record cases on b748f3d."""

import pytest

from demo.autofocus import FocusConfig, run_focus
from demo.web_bridge import Bridge
from test_autofocus_frozen import SimpleSource
from test_workflow_focus import _pixels, _prepare_target
from test_scan_workflow import answer_until_idle, send


@pytest.mark.parametrize("origin", [-1, 0, 99, 19901, 20000, 20001])
def test_require_full_absolute_search_window_before_first_move(origin):
    source = SimpleSource()
    source.z = origin
    result = run_focus(source, FocusConfig.from_config())
    assert source.moves == [] and source.captures == 0
    assert result["status"] == "failed" and result["reason"] == "invalid_search_window"
    assert result["z_focus_um"] is None and "search_window_um" not in result


@pytest.mark.parametrize("origin", [100, 19900])
def test_inclusive_boundaries(origin):
    source = SimpleSource()
    source.z = origin
    result = run_focus(source, FocusConfig.from_config())
    assert result["reason"] == "coarse_flat_curve"
    assert min(source.moves) == origin - 100 and max(source.moves) == origin + 100
    assert all(0 <= z <= 20000 for z in source.moves)


def test_out_of_range_readback_is_not_a_position():
    class BrokenSource(SimpleSource):
        def move_to(self, z_um):
            super().move_to(z_um)
            return -1

    source = BrokenSource()
    result = run_focus(source, FocusConfig.from_config())
    assert result["reason"] == "search_window_exceeded"
    assert result["moves"][0]["z_um"] is None
    assert result["z_focus_um"] is None
    assert len(source.moves) == 1 and source.captures == 0


def test_mock_target_focus_write_failure_cannot_publish_usable_z(tmp_path):
    bridge = Bridge(tmp_path / "out", config_path=tmp_path / "kiosk.json", tick=.01, timeout=6)
    try:
        (bridge.root / "focus").touch()
        target_id = _prepare_target(bridge, _pixels())
        send(bridge, "arm", {"mode": "session"})
        send(bridge, "target.focus", {"id": target_id})
        state, _ = answer_until_idle(bridge)
        focus = state["target_focus"]
        assert focus["status"] == "failed" and focus["reason"] == "focus_record_failed"
        assert focus["record"] is None and focus["record_error"]
        assert "保存" in focus["message"]
        assert focus["Z_focus"] is focus["z_focus_um"] is state["targets"][0]["Z_focus"] is None
        assert state["phase"] == "review" and not state["busy"]
    finally:
        bridge.close()
