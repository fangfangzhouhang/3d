"""Progress counts planned motor segments, not frames or streaming updates."""
from itertools import groupby
import pytest

from demo.autofocus import FocusConfig, run_focus
from test_autofocus_scoring import SyntheticStack, adaptive, curve


@pytest.mark.parametrize("config", [FocusConfig.from_config(), adaptive(), adaptive(approach_direction="down")])
def test_focus_progress_includes_setup_return_and_real_selected_plane(config):
    stack = SyntheticStack(curve(406, 7))
    events = []

    def progress(stage, segment, total, height, samples, return_z_um):
        assert stack.position_um() == height
        assert 1 <= segment <= total
        events.append((stage, segment, total, height, len(samples), return_z_um))

    report = run_focus(stack, config, progress=progress)
    assert report["status"] == "focused"
    assert [r["z_um"] for r in report["moves"]] == stack.moves
    assert events[-1][3] == events[-1][5] == report["z_focus_um"]
    assert events[-1][4] == len(report["samples"])
    counts = {}
    for stage, group in groupby(events, key=lambda row: row[0]):
        rows = list(group)
        total = rows[0][2]
        assert {r[2] for r in rows} == {total}
        assert [s for s, _ in groupby(r[1] for r in rows)] == list(range(1, total+1))
        assert all(r[5] == (report["z_focus_um"] if stage == "return" else None) for r in rows)
        counts[stage] = total
    assert list(counts)[:2] == ["coarse", "fine"] and list(counts)[-1] == "return"
    assert sum(counts.values()) == len(stack.moves)


def test_wide_peak_return_display_uses_selected_plane(monkeypatch):
    from demo import autofocus
    # Coarse stage picks a clear peak, fine stage has a broad, asymmetric top.
    values = iter([8, 55, 100, 99, 98, 65, 9] * 2)
    monkeypatch.setattr(autofocus, "score_gray", lambda *_: next(values))
    config = FocusConfig.from_config({"coarse_step_um": 10, "fine_step_um": 5,
                                     "search_half_window_um": 30, "fine_half_window_um": 15})
    targets = []
    result = run_focus(SyntheticStack(curve(400, 7)), config,
                       progress=lambda *row: targets.append(row[-1]) if row[0] == "return" else None)
    assert result["status"] == "focused"
    assert set(targets) == {result["z_focus_um"]}
    fine = [s for s in result["samples"] if s["phase"] == "fine"]
    assert result["z_focus_um"] != max(fine, key=lambda s: s["score"])["z_um"]
