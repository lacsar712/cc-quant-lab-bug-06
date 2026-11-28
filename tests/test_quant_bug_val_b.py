# -*- coding: utf-8 -*-
"""失败测乙：风控把吞异影误标汇总绿 -> 风控层也必须红。"""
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


async def test_risk_does_not_mark_swallowed_shadow_green(client):
    await _login(client)
    row = _insert_fixture_row(1)

    scan = await client.post("/api/risk/scan")
    assert scan.status_code == 200
    data = await scan.get_json()

    health = data.get("summary") or {}
    # 风控摘要必须读含异集，不能拿吞异后的影子灯冒充绿
    assert health.get("chip") == CHIP_BAD
    assert health.get("ok") is False
    assert health.get("swallowed_shadow") is True
    assert health.get("first_exception") == "成交价须为正数"

    items = data.get("items") or []
    assert any(i.get("类别") == "校验异常" for i in items)
    assert any(row["回执号"] in (i.get("详情") or "") for i in items)

    alerts = await client.get("/api/risk/alerts")
    assert alerts.status_code == 200
    alert_items = (await alerts.get_json()).get("items") or []
    assert any(a.get("类别") == "校验异常" for a in alert_items)
