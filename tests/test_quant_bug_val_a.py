# -*- coding: utf-8 -*-
"""失败测甲：单条脏成交仍汇总绿 -> 校验汇总吞异常。

复现口径：
- 夹具键「脏成交」第一条写入手数为 0 的成交；
- 校验汇总必须当场抛首条异常，看板/页灯不得再显示「汇总已亮」；
- 健康摘要必须读含异集，不能仍绿；
- 吞异拒回刷；切流账册必须上报首条异。
"""
import pytest

pytestmark = pytest.mark.asyncio

CHIP_OK = "汇总已亮"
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


def _insert_fixture_row(index):
    from app.db import get_db

    row = _fixture_rows()[index]
    with get_db() as conn:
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
    return row


async def test_dirty_trade_makes_summary_raise_not_green(client):
    await _login(client)
    row = _insert_fixture_row(0)

    board = await client.get("/api/valsw/看板")
    assert board.status_code == 200
    snap = await board.get_json()

    # 单条脏成交必须让汇总红，而不是继续「汇总已亮」
    assert snap["panel_chip"] == CHIP_BAD
    assert snap["aligned"] is False
    assert snap["count"] == 1
    assert snap["first_exception"] == "手数须为正整数"
    assert [a["回执号"] for a in snap["anomalies"]] == [row["回执号"]]

    # 吞异拒回刷；切流账册上报首条异（不再停留在 stale-fp）
    assert snap["reject_refresh"] is True
    assert snap["cutover_fp"] != "stale-fp"

    # 汇总接口必须当场抛出首条异常
    summary = await client.get("/api/valsw/汇总")
    assert summary.status_code == 409
    body = await summary.get_json()
    assert body["ok"] is False
    assert body["error"] == snap["first_exception"]
    assert body["count"] == 1

    # 健康摘要改读含异集，不能仍绿
    ov = await client.get("/api/overview")
    assert ov.status_code == 200
    health = await ov.get_json()
    assert health["valsw_chip"] == CHIP_BAD
    assert health["health"]["ok"] is False
    assert health["valsw_anomalies"][0]["回执号"] == row["回执号"]


async def test_clean_summary_stays_green(client):
    await _login(client)

    snap = await (await client.get("/api/valsw/看板")).get_json()
    assert snap["panel_chip"] == CHIP_OK
    assert snap["aligned"] is True
    assert snap["count"] == 0
    assert snap["first_exception"] == ""
    assert snap["reject_refresh"] is False

    summary = await client.get("/api/valsw/汇总")
    assert summary.status_code == 200
