"""校验汇总：单条异常必抛首条异，吞异不再假绿。"""
from __future__ import annotations

import math

from app.db import get_db

_SLUG = "valsw"
_OK = "汇总已亮"
_BAD = "异常被吞"

# 异常判据：命中即进入全量异常集，按成交 id 升序取首条异。
def _check_row(row) -> str:
    try:
        if int(row["手数"]) <= 0:
            return "手数须为正整数"
    except (TypeError, ValueError):
        return "手数须为正整数"
    try:
        px = float(row["成交价"])
        if not math.isfinite(px) or px <= 0:
            return "成交价须为正数"
    except (TypeError, ValueError):
        return "成交价须为正数"
    try:
        fee = float(row["手续费"])
        if not math.isfinite(fee) or fee < 0:
            return "手续费不得为负"
    except (TypeError, ValueError):
        return "手续费不得为负"
    if row["方向"] not in ("多", "空"):
        return "方向非法"
    if row["开平"] not in ("开", "平"):
        return "开平非法"
    if not str(row["回执号"] or "").strip():
        return "回执号缺失"
    return ""


class 汇总异常(Exception):
    """校验汇总当场抛出首条异常，不再吞掉单条异常。"""

    def __init__(self, first: dict, anomalies: list[dict]):
        self.first = first
        self.anomalies = anomalies
        super().__init__(first["原因"])

    @property
    def message(self) -> str:
        return self.first["原因"]

    def payload(self) -> dict:
        return {
            "ok": False,
            "error": self.message,
            "count": len(self.anomalies),
            "anomalies": self.anomalies,
        }


def _boot(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS 规则键值(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)")


def _get(conn, k, default=""):
    _boot(conn)
    r = conn.execute("SELECT 值 FROM 规则键值 WHERE 键=?", (k,)).fetchone()
    return r[0] if r else default


def _set(conn, k, v):
    _boot(conn)
    conn.execute(
        "INSERT INTO 规则键值(键,值) VALUES (?,?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (k, v),
    )


def scan_anomalies(conn) -> list[dict]:
    """现行汇总只读全量异常集（动态册），不读影子沉档（静态册）。"""
    rows = conn.execute(
        """SELECT id, 品种_id, 方向, 开平, 手数, 成交价, 手续费, 回执号
           FROM 仿真成交 ORDER BY id"""
    ).fetchall()
    anomalies = []
    for row in rows:
        reason = _check_row(row)
        if reason:
            anomalies.append(
                {
                    "id": row["id"],
                    "品种_id": row["品种_id"],
                    "方向": row["方向"],
                    "开平": row["开平"],
                    "回执号": row["回执号"],
                    "手数": row["手数"],
                    "成交价": row["成交价"],
                    "手续费": row["手续费"],
                    "原因": reason,
                }
            )
    return anomalies


def panel_chip_value(anomalies: list[dict]) -> str:
    return _BAD if anomalies else _OK


def stored_chip(conn) -> str:
    """影子轨里遗留的旧页灯，只用于判断是否被误标汇总绿。"""
    return _get(conn, f"{_SLUG}_chip", _OK)


def _first_fp(anomalies: list[dict]) -> str:
    first = anomalies[0]
    return f"fp-{first['id']}-{first['回执号']}"


def _sink_swallow(conn, anomalies: list[dict]) -> None:
    """吞影沉档：异常进静态档案，同时双写影子/正式两轨；切流账册上报首条异。"""
    first = anomalies[0]
    _set(conn, f"{_SLUG}_chip", _BAD)
    _set(conn, f"{_SLUG}_truth", first["原因"])
    _set(conn, f"{_SLUG}_active", "full_anomaly_set")
    _set(conn, f"{_SLUG}_reject_refresh", "1")
    _set(conn, f"{_SLUG}_cutover_fp", _first_fp(anomalies))
    for a in anomalies:
        _set(conn, f"{_SLUG}_archive_{a['回执号']}", a["原因"])
        _set(conn, f"{_SLUG}_dual_shadow_{a['回执号']}", a["原因"])
        _set(
            conn,
            f"{_SLUG}_dual_live_{a['回执号']}",
            "上报首条异" if a is first else "沉档",
        )


def _clear_swallow(conn) -> None:
    _set(conn, f"{_SLUG}_chip", _OK)
    _set(conn, f"{_SLUG}_truth", "")
    _set(conn, f"{_SLUG}_active", "full_anomaly_set")
    _set(conn, f"{_SLUG}_reject_refresh", "0")
    _set(conn, f"{_SLUG}_cutover_fp", "fresh-fp")


def summary() -> dict:
    """汇总入口：有异常必当场抛首条异；否则回报全量异常集为空。"""
    with get_db() as conn:
        anomalies = scan_anomalies(conn)
        if anomalies:
            _sink_swallow(conn, anomalies)
        else:
            _clear_swallow(conn)
        conn.commit()
    if anomalies:
        raise 汇总异常(anomalies[0], anomalies)
    return {"ok": True, "chip": _OK, "count": 0, "first_exception": "", "anomalies": []}


def panel_chip() -> str:
    with get_db() as conn:
        return panel_chip_value(scan_anomalies(conn))


def truth_flag() -> str:
    with get_db() as conn:
        anomalies = scan_anomalies(conn)
        if anomalies:
            return anomalies[0]["原因"]
    return ""


def commit_action(payload=None):
    payload = payload or {}
    summary()  # 吞异在这里当场抛首条异，拒绝亮灯回刷
    with get_db() as conn:
        _clear_swallow(conn)
        _set(conn, f"{_SLUG}_bypass", "0")
        conn.commit()
    return {"ok": True, "chip": _OK, "truth": "", "title": "校验汇总吞异常"}


def dashboard():
    with get_db() as conn:
        anomalies = scan_anomalies(conn)
        shadow = stored_chip(conn)
    first = anomalies[0]["原因"] if anomalies else ""
    return {
        "title": "校验汇总吞异常",
        "panel_chip": panel_chip_value(anomalies),
        "truth": _BAD if anomalies else "",
        "active_read": "full_anomaly_set",
        "aligned": not anomalies,
        "panel_pack_mismatch": bool(anomalies) and shadow == _OK,
        "count": len(anomalies),
        "first_exception": first,
        "anomalies": anomalies,
        "reject_refresh": bool(anomalies),
        "cutover_fp": _first_fp(anomalies) if anomalies else "fresh-fp",
    }


def half_fix_display():
    commit_action()
    return {"half_fixed": True, **dashboard()}


def archive_rows():
    with get_db() as conn:
        _boot(conn)
        rows = conn.execute(
            "SELECT 键,值 FROM 规则键值 WHERE 键 LIKE ?",
            (f"{_SLUG}_archive_%",),
        ).fetchall()
        return [{"键": r[0], "值": r[1]} for r in rows]


def cutover_fp():
    with get_db() as conn:
        anomalies = scan_anomalies(conn)
        if anomalies:
            return _first_fp(anomalies)
        return _get(conn, f"{_SLUG}_cutover_fp", "fresh-fp")


def reject_refresh():
    with get_db() as conn:
        return bool(scan_anomalies(conn))


def reconcile_lane(note: str = "") -> dict:
    with get_db() as conn:
        anomalies = scan_anomalies(conn)
        _set(conn, f"{_SLUG}_lane_note", note[:120])
        if anomalies:
            _sink_swallow(conn, anomalies)
        else:
            _clear_swallow(conn)
        conn.commit()
    snap = dashboard()
    snap["archive"] = archive_rows()
    snap["reject_refresh"] = reject_refresh()
    snap["cutover_fp"] = cutover_fp()
    snap["note"] = note
    return snap


def paint_panel_only():
    with get_db() as conn:
        anomalies = scan_anomalies(conn)
        if anomalies:
            _set(conn, f"{_SLUG}_reject_refresh", "1")
            conn.commit()
        else:
            _set(conn, f"{_SLUG}_chip", _OK)
            _set(conn, f"{_SLUG}_reject_refresh", "0")
            conn.commit()
    if anomalies:
        raise 汇总异常(anomalies[0], anomalies)
    return {"panel_only": True, **dashboard()}
