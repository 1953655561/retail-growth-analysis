"""Streamlit 经营看板：读 data/processed/*.csv 与 reports/numbers.json，不重算口径。

运行：streamlit run dashboard/app.py
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
P = ROOT / "data" / "processed"

st.set_page_config(page_title="零售经营看板 · Online Retail II", layout="wide", page_icon="📊")


@st.cache_data
def load():
    d = {
        "mk": pd.read_csv(P / "monthly_kpi.csv"),
        "dec": pd.read_csv(P / "monthly_decomposition.csv"),
        "no": pd.read_csv(P / "monthly_new_old.csv"),
        "coh": pd.read_csv(P / "cohort_retention.csv"),
        "cs": pd.read_csv(P / "customer_summary.csv"),
        "cr": pd.read_csv(P / "country_rank.csv"),
        "pa": pd.read_csv(P / "product_abc.csv"),
        "mct": pd.read_csv(P / "monthly_country_top.csv"),
        "summary": json.loads((P / "summary_metrics.json").read_text(encoding="utf-8")),
        "causal": json.loads((P / "causal_results.json").read_text(encoding="utf-8")),
        "perm": pd.read_csv(P / "causal_permutation_draws.csv")["perm_att"].to_numpy(),
    }
    d["no"]["ym"] = d["no"]["ym"].astype(str).str[:7]
    d["mct"]["ym"] = d["mct"]["ym"].astype(str)
    return d


D = load()
S = D["summary"]
mk = D["mk"]

st.title("零售经营看板 · Online Retail II（2009-12 ~ 2011-11）")
st.caption("口径：清洗后有效销售明细（776,577 行），24 个完整月；箭头说明来自 `reports/关键数字表.md` 与 `docs/指标口径.md`。")

# ---------------- 侧边栏
with st.sidebar:
    st.header("筛选")
    months = list(mk["ym"])
    sel = st.selectbox("下钻月份", months, index=len(months) - 1)
    st.markdown("---")
    st.markdown("**页面**：概览 → 留存 → 客户与商品 → 因果评估")
    st.caption("数据由 `python scripts/run_all.py` 生成；本看板只读结果，不改口径。")

row = mk.set_index("ym").loc[sel]
drow = D["dec"].set_index("ym").loc[sel]
nrow = D["no"].set_index("ym").loc[sel]

# ---------------- 顶部 KPI（所选月份）
st.subheader(f"{sel} 月度快照")
c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("GMV（英镑）", f"{row['gmv']:,.2f}", f"{row['gmv_mom_pct']:+.2f}% 环比")
c2.metric("订单数", f"{int(row['orders']):,}", f"{row['orders_mom_pct']:+.2f}% 环比")
c3.metric("活跃客户", f"{int(row['active_customers']):,}", f"{row['customers_mom_pct']:+.2f}% 环比")
c4.metric("客单价 AOV", f"{row['aov']:,.2f}", f"{row['aov_mom_pct']:+.2f}% 环比")
c5.metric("新客 GMV 占比", f"{nrow['new_gmv_share']*100:.2f}%", f"新客 {int(nrow['new_customers'])} 人")
c6.metric("GMV 排名", f"第 {int(row['gmv_rank'])} 名", f"累计 {row['cum_gmv']/1e6:.2f} 百万")

tab1, tab2, tab3, tab4 = st.tabs(["📈 月度经营与下钻", "🔁 留存与同期群", "👥 客户与商品", "🧪 因果评估（NSW）"])

with tab1:
    left, right = st.columns([3, 2])
    with left:
        fig = go.Figure()
        fig.add_bar(x=mk["ym"], y=mk["gmv"] / 10000, name="月度 GMV（万英镑）", marker_color="#2f5d8a")
        fig.add_scatter(x=mk["ym"], y=mk["gmv_mom_pct"], name="环比 %", yaxis="y2", mode="lines+markers",
                        line=dict(color="#d97b29"))
        fig.update_layout(title="月度 GMV 与环比（9–11 月旺季，12 月回落）", height=380,
                          yaxis=dict(title="万英镑"), yaxis2=dict(title="环比 %", overlaying="y", side="right"),
                          legend=dict(orientation="h", y=1.12), margin=dict(t=70, b=10))
        st.plotly_chart(fig, width="stretch")
    with right:
        st.markdown(f"**{sel} 的 GMV 变动归因**（对数分解，ΔlnGMV = {drow['gmv_log_growth_pct']:.2f}%）")
        fig2 = go.Figure(go.Bar(
            x=[drow["customers_contrib_pp"], drow["frequency_contrib_pp"], drow["aov_contrib_pp"]],
            y=["活跃客户", "购买频次", "客单价"], orientation="h",
            marker_color=["#2f5d8a" if v >= 0 else "#c0392b" for v in
                          [drow["customers_contrib_pp"], drow["frequency_contrib_pp"], drow["aov_contrib_pp"]]],
            text=[f"{v:+.2f} pp" for v in [drow["customers_contrib_pp"], drow["frequency_contrib_pp"], drow["aov_contrib_pp"]]],
            textposition="outside",
        ))
        fig2.update_layout(title="各因子对当月 GMV 变动的贡献（pp）", height=300, margin=dict(t=50, b=10),
                           xaxis=dict(title="pp"))
        st.plotly_chart(fig2, width="stretch")

    st.markdown("#### 月度指标明细（SQL 窗口函数输出）")
    show = mk[["ym", "gmv", "orders", "active_customers", "aov", "arpu", "gmv_mom_pct", "orders_mom_pct",
               "aov_mom_pct", "customers_mom_pct", "gmv_yoy_pct", "cum_gmv", "gmv_rank"]].copy()
    show.columns = ["月份", "GMV", "订单", "活跃客户", "客单价", "人均贡献", "GMV环比%", "订单环比%", "客单环比%",
                    "客户环比%", "GMV同比%", "累计GMV", "GMV排名"]
    st.dataframe(show.style.format({"GMV": "{:,.2f}", "客单价": "{:,.2f}", "人均贡献": "{:,.2f}", "累计GMV": "{:,.2f}",
                                    "GMV环比%": "{:+.2f}", "订单环比%": "{:+.2f}", "客单环比%": "{:+.2f}",
                                    "客户环比%": "{:+.2f}", "GMV同比%": "{:+.2f}"}, na_rep="—"),
                 width="stretch", hide_index=True, height=300)
    st.markdown(f"#### {sel} 非英国国家 Top5（分区排名）")
    sub = D["mct"][D["mct"]["ym"] == sel]
    if len(sub):
        st.dataframe(sub[["country", "gmv", "orders", "country_rank_in_month"]].rename(
            columns={"country": "国家", "gmv": "GMV", "orders": "订单", "country_rank_in_month": "当月排名"}),
            hide_index=True, width="stretch")
    else:
        st.info("该月无非英国国家的记录。")

with tab2:
    c1, c2, c3 = st.columns(3)
    c1.metric("复购客户占比", f"{S['overall']['repeat_customer_rate']*100:.2f}%",
              f"{S['overall']['repeat_customers']:,} / {S['overall']['customers_total']:,} 人")
    c2.metric("首购次月加权留存", f"{S['retention']['m1_weighted_retention']*100:.2f}%", f"{S['retention']['m1_cohorts_n']} 个同期群")
    c3.metric("3 个月内复购率", f"{S['retention']['within_3m_repurchase_mean']*100:.2f}%",
              f"复购间隔中位 {S['repurchase']['median_gap_days']:.1f} 天")
    coh = D["coh"]
    piv = coh.pivot(index="cohort", columns="month_index", values="retention_rate").astype(float) * 100
    fig3 = px.imshow(piv, aspect="auto", color_continuous_scale="YlGnBu", zmin=0, zmax=50,
                     labels=dict(x="首购后第几个月", y="同期群（首购月）", color="留存率%"),
                     title="同期群留存热力图（%）")
    fig3.update_xaxes(tickprefix="M+", dtick=1)
    fig3.update_layout(height=620, margin=dict(t=60, b=10))
    st.plotly_chart(fig3, width="stretch")
    st.caption("M+0 为首购当月（100%）；M+1 为次月留存。2009-12 群含数据起点前的老客户（左截断），留存偏高。")

with tab3:
    left, right = st.columns(2)
    with left:
        cs = D["cs"].sort_values("total_spend", ascending=False).reset_index(drop=True)
        cum = cs["total_spend"].cumsum() / cs["total_spend"].sum() * 100
        pct = (cs.index + 1) / len(cs) * 100
        fig4 = go.Figure()
        fig4.add_scatter(x=pct, y=cum, mode="lines", name="累计 GMV 占比", line=dict(color="#2f5d8a", width=3))
        fig4.add_scatter(x=[0, 100], y=[0, 100], mode="lines", name="均分参考线", line=dict(dash="dash", color="#8a8f98"))
        top = S["overall"]["top10pct_customers_gmv_share"] * 100
        fig4.add_scatter(x=[10], y=[top], mode="markers+text", text=[f"Top10% 贡献 {top:.2f}%"], textposition="middle right",
                         marker=dict(color="#c0392b", size=10), showlegend=False)
        fig4.update_layout(title="客户消费集中度（帕累托）", height=380, xaxis=dict(title="客户累计占比 %"),
                           yaxis=dict(title="累计 GMV 占比 %"))
        st.plotly_chart(fig4, width="stretch")
    with right:
        dec = pd.DataFrame(S["spend_deciles"])
        dec["组"] = ["D1（消费最高 10%）", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10（最低 10%）"]
        fig5 = px.bar(dec, x="组", y="gmv_share", text=dec["gmv_share"].map(lambda v: f"{v*100:.1f}%"),
                      title="消费十分位：各组贡献的 GMV 占比", color="gmv_share", color_continuous_scale="Blues")
        fig5.update_layout(height=380, showlegend=False, coloraxis_showscale=False, yaxis=dict(tickformat=".0%", title="GMV 占比"))
        st.plotly_chart(fig5, width="stretch")
    left2, right2 = st.columns(2)
    with left2:
        cr = D["cr"].head(10).iloc[::-1]
        fig6 = px.bar(cr, x="gmv_share", y="country", orientation="h", title="国家/地区 GMV 占比 Top10",
                      text=cr["gmv_share"].map(lambda v: f"{v*100:.2f}%"))
        fig6.update_layout(height=420, xaxis=dict(tickformat=".0%", title="GMV 占比"), yaxis=dict(title=""))
        st.plotly_chart(fig6, width="stretch")
    with right2:
        pa = D["pa"]
        abc = pa.groupby("abc_class").agg(商品数=("stock_code", "nunique"), GMV=("gmv", "sum")).reset_index()
        abc["GMV占比"] = (abc["GMV"] / abc["GMV"].sum() * 100).round(2)
        fig7 = px.bar(abc, x="abc_class", y="GMV占比", text="GMV占比", title="商品 ABC 分层：GMV 占比")
        fig7.update_layout(height=250, margin=dict(t=50, b=10))
        st.plotly_chart(fig7, width="stretch")
        st.dataframe(pa.head(8)[["stock_code", "description", "gmv", "units", "n_orders", "gmv_rank", "abc_class"]]
                     .rename(columns={"stock_code": "编码", "description": "商品", "gmv": "GMV", "units": "件数",
                                      "n_orders": "订单数", "gmv_rank": "排名", "abc_class": "ABC"}),
                     hide_index=True, width="stretch", height=250)

with tab4:
    C = D["causal"]
    st.caption("NSW / LaLonde 就业培训数据（445 人：处理组 185 / 对照组 260）；1:2 卡尺匹配后两期 DID（1975→1978）。")
    a, b_, c_ = st.columns(3)
    a.metric("匹配后 DID ATT", f"${C['did']['att']:,.2f}", f"95%CI [{C['did']['ci95_cluster'][0]:,.0f}, {C['did']['ci95_cluster'][1]:,.0f}]")
    b_.metric("PSM 横截面 ATT", f"${C['psm_cross_section']['att']:,.2f}", f"95%CI [{C['psm_cross_section']['ci95_bootstrap'][0]:,.0f}, {C['psm_cross_section']['ci95_bootstrap'][1]:,.0f}]")
    c_.metric("匹配后最大|偏差|", f"{C['balance']['max_abs_bias_after_pct']:.2f}%", "匹配前 30.40%")
    l3, r3 = st.columns(2)
    with l3:
        bal = pd.DataFrame(C["balance"]["table"])
        fig8 = go.Figure()
        fig8.add_bar(y=bal["covariate"], x=bal["bias_before_pct"], orientation="h", name="匹配前", marker_color="#d97b29")
        fig8.add_bar(y=bal["covariate"], x=bal["bias_after_pct"], orientation="h", name="匹配后", marker_color="#2f5d8a")
        fig8.add_vline(x=0, line_color="#8a8f98")
        fig8.add_vline(x=10, line_dash="dash", line_color="#c0392b")
        fig8.add_vline(x=-10, line_dash="dash", line_color="#c0392b")
        fig8.update_layout(barmode="group", title="PSM 平衡性：标准化偏差（%）", height=380)
        st.plotly_chart(fig8, width="stretch")
    with r3:
        g = pd.DataFrame(C["parallel_trend"]["group_means"])
        fig9 = go.Figure()
        fig9.add_scatter(x=["1974 前测", "1975 前测", "1978 后测"], y=g["treated_matched"], name="处理组（匹配后）",
                         mode="lines+markers", line=dict(color="#2f5d8a", width=3))
        fig9.add_scatter(x=["1974 前测", "1975 前测", "1978 后测"], y=g["control_matched"], name="对照组（匹配后）",
                         mode="lines+markers", line=dict(color="#d97b29", width=3))
        fig9.update_layout(title="前测趋势与后测（美元/年，无 1976–77）", height=380, yaxis=dict(title="年均收入（美元）"))
        st.plotly_chart(fig9, width="stretch")
    st.markdown("#### 安慰剂检验：200 次随机置换（重跑匹配 + DID）")
    fig10 = go.Figure(go.Histogram(x=D["perm"], nbinsx=24, marker_color="#9fb8d0"))
    fig10.add_vline(x=C["did"]["att"], line_color="#c0392b", line_width=3)
    fig10.update_layout(height=320, xaxis=dict(title="伪处理效应（美元）"), yaxis=dict(title="次数"),
                        title=f"伪 ATT 均值 {C['placebo_permutation']['perm_mean']:,.2f}，双侧 p = {C['placebo_permutation']['p_two_sided']:.3f}")
    st.plotly_chart(fig10, width="stretch")
    st.caption("完整解读见 reports/02_活动效果评估.md（含前测趋势差 -425.61 美元、p=0.0800 的局限说明）。")
