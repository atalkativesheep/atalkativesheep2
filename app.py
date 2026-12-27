# -*- coding: utf-8 -*-
import sys
from pathlib import Path

# 关键步骤：将 scripts 目录加入 Python 搜索路径
# 这段代码必须在其他导入之前执行
root_dir = Path(__file__).resolve().parent
scripts_dir = root_dir / "scripts"
if str(scripts_dir) not in sys.path:
    sys.path.insert(0, str(scripts_dir))

import json
import os
from types import SimpleNamespace

import pandas as pd
import streamlit as st

st.set_page_config(page_title="日内板块强度监控", layout="wide")
st.title("📊 日内板块强度差值监控")

CSV_PATH = root_dir / "data" / "intraday_strength.csv"

def render(df):
    def tags_of(row):
        t = []
        rank = row.get("今日排名")
        st_val = row.get("今日强度")
        if pd.notna(rank) and rank <= 10 and pd.notna(st_val) and st_val > 1500:
            t.append("🔥日内强")
        fs = row.get("5日累计强度")
        r5 = row.get("5日排名")
        if pd.notna(fs) and fs > 5000 and pd.notna(r5) and r5 <= 10:
            t.append("📈5日强")
        d = row.get("强度差")
        if pd.notna(d) and 1000 < d < 6500:
            t.append("⚡差值优")
        return " ".join(t)

    df = df.copy()
    df["标注"] = df.apply(tags_of, axis=1)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("板块总数", len(df))
    c2.metric("🔥 日内强", int(df["标注"].str.contains("日内强").sum()))
    c3.metric("📈 5日强", int(df["标注"].str.contains("5日强").sum()))
    c4.metric("⚡ 差值优", int(df["标注"].str.contains("差值优").sum()))

    only_hits = st.checkbox("只看命中至少一条标注的板块", value=True)
    view = df[df["标注"] != ""] if only_hits else df
    view = view.sort_values("今日排名", na_position="last")
    st.dataframe(view, use_container_width=True, hide_index=True)

if CSV_PATH.exists():
    render(pd.read_csv(CSV_PATH))
else:
    st.warning("还没有 data/intraday_strength.csv。")

if st.button("🔄 立即抓取一次"):
    try:
        if "kpl" not in st.secrets:
            st.error("请先在 Streamlit Cloud 的 Secrets 里配置 [kpl] device_id / token")
        else:
            cfg_path = "/tmp/kpl_config.json"
            s = st.secrets["kpl"]
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump({
                    "device_id": s.get("device_id", ""),
                    "token": s.get("token", ""),
                    "user_id": s.get("user_id", ""),
                    "version": s.get("version", "5.23"),
                    "version_legacy": s.get("version_legacy", "5.19"),
                }, f, ensure_ascii=False)

            # 直接从 scripts 目录导入（现在 sys.path 已包含它）
            import intraday_strength as _intra

            args = SimpleNamespace(
                config=cfg_path,
                list=str(root_dir / "scripts" / "kpl_list.csv"),
                out=str(CSV_PATH),
                days=5,
                top5d=10,
                limit=50,
                sleep=0.6,
                today_offset=0,
                encoding="utf-8-sig",
                verbose=False,
                legacy_domain=False,
            )
            with st.spinner("抓取中，约 1~2 分钟..."):
                _intra.run(args)
            st.success("抓取完成，正在刷新")
            st.rerun()
    except Exception as e:
        st.error(f"抓取失败：{e}")