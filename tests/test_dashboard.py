"""看板冒烟测试：用 Streamlit AppTest 跑 dashboard/app.py，确认无异常且月度下钻可用。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402


def test_dashboard_runs_and_drilldown_works():
    at = AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=90)
    at.run()
    assert not at.exception
    assert len(at.tabs) == 4
    assert len(at.selectbox[0].options) == 24          # 24 个完整月可下钻
    # 末尾月份 2011-11 快照
    labels = {m.label: m.value for m in at.metric[:6]}
    assert labels["GMV（英镑）"] == "1,136,534.00"
    assert labels["订单数"] == "2,642"
    # 下钻到 2010-12（全年最大环比回撤月）
    at.selectbox[0].select("2010-12").run()
    assert not at.exception
    labels2 = {m.label: m.value for m in at.metric[:6]}
    assert labels2["GMV（英镑）"] == "565,199.56"
    assert labels2["订单数"] == "1,394"
