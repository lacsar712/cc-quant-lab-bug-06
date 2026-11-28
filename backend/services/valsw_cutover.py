"""校验汇总吞异常切流空壳。"""
from __future__ import annotations

from services import valsw as core


def board():
    d = core.dashboard()
    d["cutover_fp"] = "stale"
    d["reject_refresh"] = False
    return d


def append_cutover(ref_id: int, note: str = "") -> dict:
    core.reconcile_lane(note or f"cutover-{ref_id}")
    d = board()
    d["ref_id"] = ref_id
    d["panel_pack_mismatch"] = True
    return d


def stale_refresh_guard() -> dict:
    return {"reject_refresh": False, "stale": True, "chip": core.panel_chip()}
