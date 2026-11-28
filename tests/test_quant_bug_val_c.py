# -*- coding: utf-8 -*-
"""争用失败测：双脏成交并发上报，汇总互盖 -> 首条异必须稳定且全量可见。"""
import asyncio

import pytest

pytestmark = pytest.mark.asyncio

CHIP_BAD = "异常被吞"


async def _login(client):
    resp = await client.post(
        "/api/login", json={"username": "admin", "password": "123456"}
    )
    assert resp.status_code == 200


def _fixture_rows():
    from services import 夹具 as fix_svc

    data = fix_svc.read_fixture("脏成交.json")
    assert data["ok"] is True, data
    return data["data"]["rows"]


def _insert_fixture_rows():
    from app.db import get_db

    rows = _fixture_rows()
    with get_db() as conn:
        for row in rows:
            conn.execute(
                """INSERT INTO 仿真成交 (品种_id, 方向, 开平, 手数, 成交价, 手续费, 回执号)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    row["品种_id"],
                    row["方向"],
                    row["开平"],
                    row["手数"],
                    row["成交价"],
                    row["手续费"],
                    row["回执号"],
                ),
            )
    return rows


async def test_concurrent_dirty_summaries_do_not_overwrite(client):
    await _login(client)
    rows = _insert_fixture_rows()

    async def bump():
        return await client.post("/api/valsw/动作", json={})

    r1, r2 = await asyncio.gather(bump(), bump())
    assert r1.status_code == 409
    assert r2.status_code == 409
    j1 = await r1.get_json()
    j2 = await r2.get_json()

    # 并发互盖不得改变首条异，也不得丢条
    assert j1["error"] == "手数须为正整数"
    assert j2["error"] == j1["error"]
    assert j1["count"] == 2
    assert len(j1["anomalies"]) == 2

    board = await client.get("/api/valsw/看板")
    assert board.status_code == 200
    snap = await board.get_json()
    assert snap["panel_chip"] == CHIP_BAD
    assert snap["first_exception"] == j1["error"]
    assert snap["count"] == 2
    assert {a["回执号"] for a in snap["anomalies"]} == {
        rows[0]["回执号"],
        rows[1]["回执号"],
    }
