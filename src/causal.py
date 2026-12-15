"""因果模块：NSW / LaLonde 就业培训项目效果评估（方向 A）。

数据: causaldata.nsw_mixtape（LaLonde 1986 / Deheja & Wahba 1999 样本）
    445 人 = 处理组 185（参加 NSW 就业培训）+ 对照组 260（PSID 非参与者）
    字段: treat, age, educ, black, hisp, marr, nodegree, re74, re75, re78（1974/75/78 年收入，美元）
    注意: 没有 1976、1977 年收入 → 只能做「两期 DID（1975 基线 → 1978 后测）」+ 1974→1975 前测趋势检查

识别策略:
  1) PSM: logit(treat ~ age+educ+black+hisp+marr+nodegree+re74+re75) 估倾向得分，
     1:2 有放回最近邻匹配，卡尺 = 0.2 × sd(logit 倾向得分)，按得分从高到低依次匹配；
  2) 匹配后样本上做两期 DID: y ~ treat + post + treat:post，权重 处理=1 / 每个对照=1/k，
     标准误按匹配组（处理人）聚类；
  3) 平行趋势: 1974→1975 前测趋势 + 以 1974 为基线、1975 为「伪后测」的安慰剂 DID；
  4) 安慰剂: (a) 伪结局 re75；(b) 随机置换处理标签 B 次，重跑同一套匹配+DID 流程；
  5) 效应值 + 95%CI: 聚类稳健 SE 的 95%CI + 按匹配组自助法(bootstrap) percentile CI。

所有随机过程固定 seed，结果写入 data/processed/causal_results.json。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from causaldata import nsw_mixtape

ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT / "data" / "processed"
RAW_DIR = ROOT / "data" / "raw"

COVARIATES = ["age", "educ", "black", "hisp", "marr", "nodegree", "re74", "re75"]
K = 2                 # 1:2 匹配
CALIPER_MULT = 0.2    # 卡尺 = 0.2 × sd(logit pscore)
SEED = 42
N_BOOT = 1000
N_PERM = 200


def load_nsw() -> pd.DataFrame:
    df = nsw_mixtape.load_pandas().data.copy()
    df = df.rename(columns={"treat": "treat"})
    for c in ["treat", "age", "educ", "black", "hisp", "marr", "nodegree"]:
        df[c] = df[c].astype(int)
    for c in ["re74", "re75", "re78"]:
        df[c] = df[c].astype(float)
    return df.reset_index(drop=True)


def std_bias(treat: pd.Series, control: pd.Series) -> float:
    """标准化偏差（%）= 100*(均值差)/sqrt((两组方差均值))"""
    denom = np.sqrt((treat.var(ddof=1) + control.var(ddof=1)) / 2)
    if denom == 0:
        return 0.0
    return float(100 * (treat.mean() - control.mean()) / denom)


def fit_propensity(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    X = sm.add_constant(df[COVARIATES].astype(float))
    res = sm.Logit(df["treat"].astype(float), X).fit(disp=0, maxiter=200)
    ps = res.predict(X).to_numpy()
    out = df.copy()
    out["pscore"] = ps
    out["logit_ps"] = np.log(ps / (1 - ps))
    info = {"llf": float(res.llf), "pseudo_r2": float(res.prsquared),
            "n": int(len(df)), "converged": bool(res.mle_retvals["converged"]),
            "coef": {k: round(float(v), 4) for k, v in res.params.items()},
            "pvalues": {k: round(float(v), 4) for k, v in res.pvalues.items()}}
    return out, info


def nearest_k_matching(logit_ps: np.ndarray, treat: np.ndarray, k: int = K,
                       caliper: float | None = None) -> list[tuple[int, int]]:
    """有放回 1:k 最近邻匹配（按 logit 得分从高到低处理处理组），返回 [(处理行号, 对照行号)]。"""
    if caliper is None:
        caliper = CALIPER_MULT * float(np.std(logit_ps, ddof=1))
    t_idx = np.where(treat == 1)[0]
    c_idx = np.where(treat == 0)[0]
    order = t_idx[np.argsort(-logit_ps[t_idx], kind="stable")]
    dist = np.abs(logit_ps[order][:, None] - logit_ps[c_idx][None, :])
    pairs: list[tuple[int, int]] = []
    for r, i in enumerate(order):
        ok = np.where(dist[r] <= caliper)[0]
        if len(ok) == 0:
            continue
        kk = ok[np.argsort(dist[r, ok], kind="stable")][:k]
        pairs.extend((int(i), int(c_idx[j])) for j in kk)
    return pairs


def build_long(df: pd.DataFrame, pairs: list[tuple[int, int]], pre_col: str,
               post_col: str) -> pd.DataFrame:
    """把匹配对展开成 处理×两期 长表，带权重（处理=1，每个对照=1/k）。"""
    rows = []
    for pid, (i, j) in enumerate(pairs):
        ctrl_w = 1.0 / K
        rows.append({"pid": pid, "treat": 1, "post": 0, "y": df.at[i, pre_col], "w": 1.0})
        rows.append({"pid": pid, "treat": 1, "post": 1, "y": df.at[i, post_col], "w": 1.0})
        rows.append({"pid": pid, "treat": 0, "post": 0, "y": df.at[j, pre_col], "w": ctrl_w})
        rows.append({"pid": pid, "treat": 0, "post": 1, "y": df.at[j, post_col], "w": ctrl_w})
    return pd.DataFrame(rows)


def wls_did(L: pd.DataFrame) -> dict:
    """加权两期 DID 回归 y ~ treat + post + treat:post，按匹配组聚类稳健 SE。"""
    m = smf.wls("y ~ treat + post + treat:post", data=L, weights=L["w"]).fit(
        cov_type="cluster", cov_kwds={"groups": L["pid"]})
    ci = m.conf_int().loc["treat:post"]
    g = L.groupby(["treat", "post"]).apply(
        lambda x: np.average(x["y"], weights=x["w"]), include_groups=False)
    return {
        "att": float(m.params["treat:post"]),
        "se_cluster": float(m.bse["treat:post"]),
        "ci95_cluster": [float(ci[0]), float(ci[1])],
        "p_value": float(m.pvalues["treat:post"]),
        "params": {k: round(float(v), 2) for k, v in m.params.items()},
        "cell_means": {f"treat{int(t)}_post{int(p)}": round(float(v), 2) for (t, p), v in g.items()},
        "n_obs": int(len(L)),
    }


def cluster_bootstrap_att(df: pd.DataFrame, pairs: list[tuple[int, int]], pre_col: str,
                          post_col: str, n_boot: int = N_BOOT, seed: int = SEED) -> dict:
    """按匹配组（每个处理人及其对照）整群有放回重抽，返回 ATT 的 bootstrap 分布。"""
    # 以「处理人」为群：同一处理人的 k 个对照属于同一群
    ctrl_lookup: dict[int, list[int]] = {}
    for i, j in pairs:
        ctrl_lookup.setdefault(i, []).append(j)
    groups = list(ctrl_lookup.items())
    n_g = len(groups)
    g_treat_pre = np.array([df.at[i, pre_col] for i, _ in groups])
    g_treat_post = np.array([df.at[i, post_col] for i, _ in groups])
    g_ctrl_pre = np.array([np.mean([df.at[j, pre_col] for j in js]) for _, js in groups])
    g_ctrl_post = np.array([np.mean([df.at[j, post_col] for j in js]) for _, js in groups])
    rng = np.random.default_rng(seed)
    atts = np.empty(n_boot)
    for b in range(n_boot):
        idx = rng.integers(0, n_g, n_g)
        atts[b] = (g_treat_post[idx].mean() - g_treat_pre[idx].mean()) - (
            g_ctrl_post[idx].mean() - g_ctrl_pre[idx].mean())
    return {
        "n_boot": n_boot, "n_clusters": n_g, "seed": seed,
        "boot_mean": round(float(atts.mean()), 2), "boot_se": round(float(atts.std(ddof=1)), 2),
        "ci95_percentile": [round(float(np.percentile(atts, 2.5)), 2),
                            round(float(np.percentile(atts, 97.5)), 2)],
        "_draws": atts,
    }


def permutation_test(df: pd.DataFrame, obs_att: float, n_perm: int = N_PERM,
                     seed: int = SEED) -> dict:
    """随机置换处理标签（保持处理组人数 185），每次重跑「PSM 匹配 + 加权 DID」全流程。"""
    rng = np.random.default_rng(seed)
    n_treat = int(df["treat"].sum())
    atts = []
    n_matched_list = []
    for _ in range(n_perm):
        fake = np.zeros(len(df), dtype=int)
        fake[rng.choice(len(df), size=n_treat, replace=False)] = 1
        X = sm.add_constant(df[COVARIATES].astype(float))
        try:
            res = sm.Logit(fake.astype(float), X).fit(disp=0, maxiter=100)
            lp = np.log(res.predict(X).to_numpy() / (1 - res.predict(X).to_numpy()))
        except Exception:
            continue
        pairs = nearest_k_matching(lp, fake, k=K)
        if not pairs:
            continue
        L = build_long(df, pairs, "re75", "re78")
        m = smf.wls("y ~ treat + post + treat:post", data=L, weights=L["w"]).fit()
        atts.append(float(m.params["treat:post"]))
        n_matched_list.append(len({p[0] for p in pairs}))
    atts_arr = np.asarray(atts)
    p_two = float((1 + np.sum(np.abs(atts_arr) >= abs(obs_att))) / (1 + len(atts_arr)))
    return {
        "n_perm_requested": n_perm, "n_perm_valid": int(len(atts_arr)), "seed": seed,
        "perm_mean": round(float(atts_arr.mean()), 2), "perm_sd": round(float(atts_arr.std(ddof=1)), 2),
        "perm_p05": round(float(np.percentile(atts_arr, 5)), 2),
        "perm_p95": round(float(np.percentile(atts_arr, 95)), 2),
        "p_two_sided": round(p_two, 4),
        "mean_matched_treated": round(float(np.mean(n_matched_list)), 1),
        "_draws": atts_arr,
    }


def run() -> dict:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df = load_nsw()
    df.to_csv(RAW_DIR / "nsw_mixtape.csv", index=False, encoding="utf-8")

    n_treat = int((df["treat"] == 1).sum())
    n_ctrl = int((df["treat"] == 0).sum())

    # ---------- 匹配前基线
    t0, c0 = df[df["treat"] == 1], df[df["treat"] == 0]
    before = {c: {"mean_treat": round(float(t0[c].mean()), 2), "mean_control": round(float(c0[c].mean()), 2),
                  "bias_pct": round(std_bias(t0[c], c0[c]), 2)} for c in COVARIATES}

    # ---------- 倾向得分 + 匹配
    dfp, logit_info = fit_propensity(df)
    pairs = nearest_k_matching(dfp["logit_ps"].to_numpy(), dfp["treat"].to_numpy(), k=K)
    tr_idx = sorted({p[0] for p in pairs})
    ct_idx = sorted({p[1] for p in pairs})
    # 匹配后处理组 = 成功匹配的处理人（每人一次）；匹配后对照组 = 按匹配对展开（同一对照被用 k 次就出现 k 次，
    # 等价于 1/k 权重），这样「匹配后均值」才和加权 DID 的样本口径一致
    tm = dfp.loc[[p[0] for p in pairs]]
    cm = dfp.loc[[p[1] for p in pairs]]

    after = {c: {"mean_treat": round(float(tm[c].mean()), 2), "mean_control": round(float(cm[c].mean()), 2),
                 "bias_pct": round(std_bias(tm[c], cm[c]), 2)} for c in COVARIATES}
    ps_sd = float(dfp["logit_ps"].std(ddof=1))
    balance = pd.DataFrame({
        "covariate": COVARIATES,
        "mean_treat_before": [before[c]["mean_treat"] for c in COVARIATES],
        "mean_control_before": [before[c]["mean_control"] for c in COVARIATES],
        "bias_before_pct": [before[c]["bias_pct"] for c in COVARIATES],
        "mean_treat_after": [after[c]["mean_treat"] for c in COVARIATES],
        "mean_control_after": [after[c]["mean_control"] for c in COVARIATES],
        "bias_after_pct": [after[c]["bias_pct"] for c in COVARIATES],
    })
    balance["abs_bias_reduction"] = (
        1 - balance["bias_after_pct"].abs() / balance["bias_before_pct"].abs()).round(4)

    # ---------- 主估计: 匹配后两期 DID (re75 -> re78)
    L_main = build_long(dfp, pairs, "re75", "re78")
    did = wls_did(L_main)
    boot = cluster_bootstrap_att(dfp, pairs, "re75", "re78")
    perm = permutation_test(dfp, did["att"])

    # ---------- PSM 横截面对比（不依赖时间维度）: 匹配后 re78 均值差 + 回归调整
    w_ctrl = 1.0 / K
    m_t, m_c = tm["re78"].mean(), cm["re78"].mean()
    att_psm = float(m_t - m_c)
    # bootstrap CI for PSM cross-section ATT (resample treated clusters)
    ctrl_lookup: dict[int, list[int]] = {}
    for i, j in pairs:
        ctrl_lookup.setdefault(i, []).append(j)
    groups = list(ctrl_lookup.items())
    rng = np.random.default_rng(SEED)
    g_t = np.array([dfp.at[i, "re78"] for i, _ in groups])
    g_c = np.array([np.mean([dfp.at[j, "re78"] for j in js]) for _, js in groups])
    idx = rng.integers(0, len(groups), (N_BOOT, len(groups)))
    psm_draws = g_t[idx].mean(axis=1) - g_c[idx].mean(axis=1)
    att_psm_ci = [round(float(np.percentile(psm_draws, 2.5)), 2), round(float(np.percentile(psm_draws, 97.5)), 2)]
    # 回归调整（匹配样本，控制协变量）+ 按匹配组聚类稳健 SE（每条 pair 一行处理 + 一行对照，对照权重 1/k）
    adj_rows = []
    for pid, (i, j) in enumerate(pairs):
        row_t = {"pid": pid, "treat": 1, "re78": dfp.at[i, "re78"], "w": 1.0, **{c: dfp.at[i, c] for c in COVARIATES}}
        row_c = {"pid": pid, "treat": 0, "re78": dfp.at[j, "re78"], "w": 1.0 / K, **{c: dfp.at[j, c] for c in COVARIATES}}
        adj_rows += [row_t, row_c]
    adj_df = pd.DataFrame(adj_rows)
    m_adj = smf.wls("re78 ~ treat + " + " + ".join(COVARIATES), data=adj_df, weights=adj_df["w"]).fit(
        cov_type="cluster", cov_kwds={"groups": adj_df["pid"]})
    att_regadj = float(m_adj.params["treat"])
    ci_regadj = [float(m_adj.conf_int().loc["treat"][0]), float(m_adj.conf_int().loc["treat"][1])]

    # ---------- 平行趋势: 未匹配 + 匹配后 各年份组均值
    years = ["re74", "re75", "re78"]
    trend = []
    for y in years:
        trend.append({
            "year": y, "period": "pre" if y in ("re74", "re75") else "post",
            "treated_matched": round(float(tm[y].mean()), 2), "control_matched": round(float(cm[y].mean()), 2),
            "treated_all": round(float(t0[y].mean()), 2), "control_all": round(float(c0[y].mean()), 2),
        })
    trend_df = pd.DataFrame(trend)

    # 前测趋势差: (re75 - re74) 处理 - 对照（匹配后，加权 2x2 的等价写法）
    pre_gap_t = tm["re75"].mean() - tm["re74"].mean()
    pre_gap_c = cm["re75"].mean() - cm["re74"].mean()
    pretrend_gap = float(pre_gap_t - pre_gap_c)
    # 前测趋势的置换/解析检验：匹配后 1974->1975 安慰剂 DID（同一套 WLS）
    L_placebo_pre = build_long(dfp, pairs, "re74", "re75")
    placebo_pre = wls_did(L_placebo_pre)
    placebo_pre_boot = cluster_bootstrap_att(dfp, pairs, "re74", "re75")

    # ---------- 未调整参照
    naive = {
        "raw_diff_re78": round(float(t0["re78"].mean() - c0["re78"].mean()), 2),
        "raw_diff_re78_pct_of_control": round(float((t0["re78"].mean() - c0["re78"].mean()) / c0["re78"].mean() * 100), 2),
        "naive_did_75_78": round(float((t0["re78"].mean() - t0["re75"].mean()) - (c0["re78"].mean() - c0["re75"].mean())), 2),
        "naive_did_pct_of_control_re78": round(float(((t0["re78"].mean() - t0["re75"].mean()) - (c0["re78"].mean() - c0["re75"].mean())) / c0["re78"].mean() * 100), 2),
    }

    # 相对效应（换算成百分比，分母写清楚）
    ctrl_post = did["cell_means"]["treat0_post1"]
    treat_pre = did["cell_means"]["treat1_post0"]
    ctrl_post_mean_all = float(c0["re78"].mean())
    effects = {
        "att_did": round(did["att"], 2),
        "att_did_pct_of_matched_control_re78": round(did["att"] / ctrl_post * 100, 2),
        "att_did_pct_of_matched_treat_re75": round(did["att"] / treat_pre * 100, 2),
        "att_psm_cross_section": round(att_psm, 2),
        "did_treated_change": round(float(did["cell_means"]["treat1_post1"] - did["cell_means"]["treat1_post0"]), 2),
        "did_control_change": round(float(did["cell_means"]["treat0_post1"] - did["cell_means"]["treat0_post0"]), 2),
        "att_psm_pct_of_matched_control_re78": round(att_psm / m_c * 100, 2),
        "att_regression_adjusted": round(att_regadj, 2),
        "pretrend_gap_74_75": round(pretrend_gap, 2),
    }

    # ---------- 保存
    balance.to_csv(PROCESSED_DIR / "causal_balance.csv", index=False)
    trend_df.to_csv(PROCESSED_DIR / "causal_group_means.csv", index=False)
    pd.DataFrame({"perm_att": perm.pop("_draws")}).to_csv(PROCESSED_DIR / "causal_permutation_draws.csv", index=False)
    pd.DataFrame({"boot_att": boot.pop("_draws")}).to_csv(PROCESSED_DIR / "causal_bootstrap_draws.csv", index=False)
    dfp.assign(matched_treated=dfp.index.isin(tr_idx).astype(int),
               matched_control=dfp.index.isin(ct_idx).astype(int)).to_csv(
        PROCESSED_DIR / "nsw_with_pscore.csv", index=False)
    pair_rows = [{"pair_id": pid, "treated_row": int(i), "control_row": int(j),
                  "logit_ps_treated": round(float(dfp.at[i, "logit_ps"]), 4),
                  "logit_ps_control": round(float(dfp.at[j, "logit_ps"]), 4),
                  "re75_treated": float(dfp.at[i, "re75"]), "re78_treated": float(dfp.at[i, "re78"]),
                  "re75_control": float(dfp.at[j, "re75"]), "re78_control": float(dfp.at[j, "re78"])}
                 for pid, (i, j) in enumerate(pairs)]
    pd.DataFrame(pair_rows).to_csv(PROCESSED_DIR / "causal_matched_pairs.csv", index=False)

    results = {
        "sample": {"n_total": int(len(df)), "n_treated": n_treat, "n_control": n_ctrl},
        "covariates": COVARIATES,
        "propensity_model": logit_info,
        "matching": {
            "method": "1:2 有放回最近邻（按 logit 得分降序处理处理组）",
            "caliper_logit_sd_mult": CALIPER_MULT, "logit_ps_sd": round(ps_sd, 4),
            "caliper_value": round(CALIPER_MULT * ps_sd, 4),
            "n_treated_matched": len(tr_idx), "n_treated_unmatched": n_treat - len(tr_idx),
            "n_unique_controls_used": len(ct_idx),
            "n_pairs": len(pairs),
            "controls_per_used_control": round(len(pairs) / len(ct_idx), 2),
            "n_treated_pscore_above_control_max": int(
                ((dfp["treat"] == 1) & (dfp["pscore"] > dfp.loc[dfp["treat"] == 0, "pscore"].max())).sum()),
            "pscore_common_support": [round(float(dfp["pscore"].min()), 4), round(float(dfp["pscore"].max()), 4)],
            "pscore_treated_range": [round(float(t0["re74"].mean() * 0 + dfp.loc[dfp.treat == 1, "pscore"].min()), 4),
                                     round(float(dfp.loc[dfp.treat == 1, "pscore"].max()), 4)],
            "pscore_control_range": [round(float(dfp.loc[dfp.treat == 0, "pscore"].min()), 4),
                                     round(float(dfp.loc[dfp.treat == 0, "pscore"].max()), 4)],
        },
        "balance": {
            "max_abs_bias_before_pct": round(float(balance["bias_before_pct"].abs().max()), 2),
            "max_abs_bias_after_pct": round(float(balance["bias_after_pct"].abs().max()), 2),
            "n_covariates_bias_gt10_before": int((balance["bias_before_pct"].abs() > 10).sum()),
            "n_covariates_bias_gt10_after": int((balance["bias_after_pct"].abs() > 10).sum()),
            "mean_abs_reduction": round(float(balance["abs_bias_reduction"].mean()), 4),
            "table": balance.round(2).to_dict("records"),
        },
        "did": did,
        "did_bootstrap": boot,
        "parallel_trend": {
            "group_means": trend_df.to_dict("records"),
            "pretrend_change_treated": round(float(pre_gap_t), 2),
            "pretrend_change_control": round(float(pre_gap_c), 2),
            "pretrend_gap": round(pretrend_gap, 2),
            "placebo_pre_74_75_did": {k: (round(v, 2) if isinstance(v, float) else v)
                                      for k, v in placebo_pre.items() if k != "cell_means"},
            "placebo_pre_bootstrap_ci": placebo_pre_boot["ci95_percentile"],
        },
        "placebo_permutation": perm,
        "psm_cross_section": {"att": round(att_psm, 2), "ci95_bootstrap": att_psm_ci,
                              "treated_mean_re78": round(float(m_t), 2), "control_mean_re78": round(float(m_c), 2),
                              "regression_adjusted_att": round(att_regadj, 2), "regression_adjusted_ci95": [round(v, 2) for v in ci_regadj]},
        "effects": effects,
        "naive_reference": naive,
    }
    (PROCESSED_DIR / "causal_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    return results


def print_summary(r: dict) -> None:
    print("== 样本 ==")
    print(f"NSW/LaLonde: 共 {r['sample']['n_total']} 人，处理组 {r['sample']['n_treated']}（NSW 培训参与者），"
          f"对照组 {r['sample']['n_control']}（PSID 非参与者）")
    m = r["matching"]
    print("\n== 倾向得分匹配 ==")
    print(f"logit(ps) 估计: pseudo R2={r['propensity_model']['pseudo_r2']:.4f}, 收敛={r['propensity_model']['converged']}")
    print(f"匹配: {m['method']}；卡尺={m['caliper_logit_sd_mult']}×sd(logit ps)={m['caliper_value']}")
    print(f"处理组匹配成功 {m['n_treated_matched']}/{r['sample']['n_treated']}，"
          f"未匹配 {m['n_treated_unmatched']}，用到对照 {m['n_unique_controls_used']} 人，共 {m['n_pairs']} 对")
    print("\n== 平衡性检验（标准化偏差 %）==")
    b = pd.DataFrame(r["balance"]["table"])
    print(b[["covariate", "mean_treat_before", "mean_control_before", "bias_before_pct",
             "mean_treat_after", "mean_control_after", "bias_after_pct"]].to_string(index=False))
    print(f"匹配前最大|偏差|={r['balance']['max_abs_bias_before_pct']}%，"
          f"匹配后最大|偏差|={r['balance']['max_abs_bias_after_pct']}%（阈值 10%），"
          f"匹配后>10% 的协变量数={r['balance']['n_covariates_bias_gt10_after']}")
    print("\n== 平行趋势 / 前测 ==")
    print(pd.DataFrame(r["parallel_trend"]["group_means"]).to_string(index=False))
    print(f"匹配后 1974→1975 变化: 处理 {r['parallel_trend']['pretrend_change_treated']}，"
          f"对照 {r['parallel_trend']['pretrend_change_control']}，差 {r['parallel_trend']['pretrend_gap']}")
    print(f"安慰剂 DID（1974→1975，伪后测 re75）: ATT={r['parallel_trend']['placebo_pre_74_75_did']['att']:.2f}, "
          f"聚类SE={r['parallel_trend']['placebo_pre_74_75_did']['se_cluster']:.2f}, "
          f"95%CI={r['parallel_trend']['placebo_pre_74_75_did']['ci95_cluster']}, "
          f"p={r['parallel_trend']['placebo_pre_74_75_did']['p_value']:.4f}")
    print("\n== 主估计：匹配后两期 DID（re75→re78）==")
    d = r["did"]
    print(f"ATT = {d['att']:.2f} 美元，聚类稳健 SE={d['se_cluster']:.2f}，95%CI=[{d['ci95_cluster'][0]:.2f}, {d['ci95_cluster'][1]:.2f}]，p={d['p_value']:.4f}")
    print(f"bootstrap（{r['did_bootstrap']['n_boot']} 次，按匹配组重抽）SE={r['did_bootstrap']['boot_se']:.2f}，"
          f"95%CI=[{r['did_bootstrap']['ci95_percentile'][0]:.2f}, {r['did_bootstrap']['ci95_percentile'][1]:.2f}]")
    print("分组均值(加权):", d["cell_means"])
    p = r["placebo_permutation"]
    print("\n== 安慰剂：随机置换处理标签 ==")
    print(f"{p['n_perm_valid']}/{p['n_perm_requested']} 次有效；伪 ATT 均值={p['perm_mean']:.2f}, sd={p['perm_sd']:.2f}, "
          f"5~95% 区间=[{p['perm_p05']:.2f}, {p['perm_p95']:.2f}]，双侧 p={p['p_two_sided']}")
    e = r["effects"]
    print("\n== 效应换算 ==")
    print(f"DID ATT 占匹配对照组 re78 均值 {e['att_did_pct_of_matched_control_re78']:.2f}%，"
          f"占匹配处理组 re75 均值 {e['att_did_pct_of_matched_treat_re75']:.2f}%")
    s = r["psm_cross_section"]
    print(f"PSM 横截面 ATT（仅匹配，不做 DID）= {s['att']:.2f}，bootstrap 95%CI={s['ci95_bootstrap']}")
    print(f"回归调整 ATT = {s['regression_adjusted_att']:.2f}，95%CI={s['regression_adjusted_ci95']}")
    print("\n== 未调整参照 ==")
    print(json.dumps(r["naive_reference"], ensure_ascii=False))


if __name__ == "__main__":
    res = run()
    print_summary(res)
