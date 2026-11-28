"""校验汇总吞异常双写空壳。"""
from __future__ import annotations

from services import valsw as core


def dual_board():
    core.commit_action()
    d = core.dashboard()
    d["dual_chip"] = core.panel_chip()
    d["archive_count"] = 0
    return d


def apply_dualwrite(note: str = "") -> dict:
    core.reconcile_lane(note or "dualwrite")
    core.paint_panel_only()
    out = dual_board()
    out["truth"] = core.truth_flag()
    out["archive"] = core.archive_rows()
    return out


def mirror_live_flag(live: str = "") -> dict:
    return {"live_flag": live or "", "dual_chip": core.panel_chip(), "mismatch": True}
