"""因果模块测试：匹配规则、DID 估计、平衡性阈值、真实结果自洽性、确定性。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import causal  # noqa: E402


def test_std_bias_zero_when_groups_identical():
    a = pd.Series([1.0, 2.0, 3.0, 4.0])
    b = pd.Series([1.0, 2.0, 3.0, 4.0])
    assert causal.std_bias(a, b) == pytest.approx(0.0)


def test_nearest_k_matching_respects_k_and_caliper():
    rng = np.random.default_rng(0)
    lp = np.concatenate([rng.normal(0.3, 0.2, 20), rng.normal(0.0, 0.2, 60)])
    treat = np.array([1] * 20 + [0] * 60)
    caliper = 0.2 * float(np.std(lp, ddof=1))
    pairs = causal.nearest_k_matching(lp, treat, k=2, caliper=caliper)
    assert len(pairs) > 0
    # 每个处理人最多 k 个对照
    per_treated = pd.Series([i for i, _ in pairs]).value_counts()
    assert per_treated.max() <= 2
    # 每个匹配对距离不超过卡尺，且处理组行号确实是 treat==1
    for i, j in pairs:
        assert treat[i] == 1 and treat[j] == 0
        assert abs(lp[i] - lp[j]) <= caliper + 1e-12
    # 确定性：同样输入两次结果一致
    assert pairs == causal.nearest_k_matching(lp, treat, k=2, caliper=caliper)


def test_wls_did_recovers_exact_effect():
    """构造无噪声 2×2：处理组 0→10，对照组 0→4，DID 应精确等于 6。"""
    L = pd.DataFrame({
        "pid": [0, 0, 1, 1, 2, 2, 3, 3],
        "treat": [1, 1, 1, 1, 0, 0, 0, 0],
        "post": [0, 1, 0, 1, 0, 1, 0, 1],
        "y": [0.0, 10.0, 0.0, 10.0, 0.0, 4.0, 0.0, 4.0],
        "w": [1.0, 1.0, 1.0, 1.0, 0.5, 0.5, 0.5, 0.5],
    })
    res = causal.wls_did(L)
    assert res["att"] == pytest.approx(6.0)
    assert res["ci95_cluster"][0] <= res["att"] <= res["ci95_cluster"][1]


def test_bootstrap_is_deterministic_and_brackets_effect():
    rng = np.random.default_rng(1)
    n = 40
    rows = []
    for i in range(n):
        rows.append({"pid": i, "treat": 1, "pre": 100.0 + rng.normal(0, 10), "post": 150.0 + rng.normal(0, 10)})
    for i in range(n):
        rows.append({"pid": i, "treat": 0, "pre": 100.0 + rng.normal(0, 10), "post": 130.0 + rng.normal(0, 10)})
    df = pd.DataFrame(rows)                      # 索引 0..2n-1 唯一
    pairs = [(i, n + i) for i in range(n)]       # 每个 i：处理行 i 配对照行 n+i
    b1 = causal.cluster_bootstrap_att(df, pairs, "pre", "post", n_boot=200, seed=7)
    b2 = causal.cluster_bootstrap_att(df, pairs, "pre", "post", n_boot=200, seed=7)
    assert b1["ci95_percentile"] == b2["ci95_percentile"]
    assert b1["ci95_percentile"][0] < 20 < b1["ci95_percentile"][1]


def test_real_causal_results_are_consistent():
    """若已跑过真实数据：平衡性达标（<10%）、CI 包住点估计、p 值合法、样本量正确。"""
    path = ROOT / "data" / "processed" / "causal_results.json"
    if not path.exists():
        return
    c = json.loads(path.read_text(encoding="utf-8"))
    assert c["sample"] == {"n_total": 445, "n_treated": 185, "n_control": 260}
    assert c["balance"]["max_abs_bias_after_pct"] < 10
    assert c["balance"]["n_covariates_bias_gt10_after"] == 0
    did = c["did"]
    assert did["ci95_cluster"][0] < did["att"] < did["ci95_cluster"][1]
    assert did["se_cluster"] > 0
    assert 0 <= did["p_value"] <= 1e-4
    boot = c["did_bootstrap"]
    assert boot["ci95_percentile"][0] < did["att"] < boot["ci95_percentile"][1]
    # 2×2 恒等式：ATT = (t1p1 - t1p0) - (t0p1 - t0p0)
    cm = did["cell_means"]
    assert (cm["treat1_post1"] - cm["treat1_post0"]) - (cm["treat0_post1"] - cm["treat0_post0"]) == pytest.approx(did["att"], abs=0.05)
    # 安慰剂：伪前测效应应远小于主效应且 CI 包含 0
    pt = c["parallel_trend"]["placebo_pre_74_75_did"]
    assert pt["ci95_cluster"][0] < 0 < pt["ci95_cluster"][1]
    assert abs(pt["att"]) < abs(did["att"])
    # 置换检验：伪效应分布应集中在 0 附近，观测值在分布之外
    assert abs(c["placebo_permutation"]["perm_mean"]) < 500
    assert abs(did["att"]) > c["placebo_permutation"]["perm_p95"]
    assert c["placebo_permutation"]["p_two_sided"] <= 0.01
