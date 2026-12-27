# -*- coding: utf-8 -*-
importpandasaspd
importstreamlitasst

st.set_page_config(page_title="日内板块强度监控", layout="wide")
st.title("📊 日内板块强度差值监控")

CSV_PATH ="data/intraday_strength.csv"

try:
df = pd.read_csv(CSV_PATH)
except FileNotFoundError:
st.warning("尚未生成数据。请等待 GitHub Actions 首次运行，或手动触发 workflow。")
    st.stop()

if df.empty:
st.warning("CSV 为空。")
    st.stop()


def tags_of(row):
t =[]
rank = row.get("今日排名")
st_val = row.get("今日强度")
if pd.notna(rank) andrank <=10 and pd.notna(st_val) andst_val >1500:
t.append("🔥日内强")
fs = row.get("5日累计强度")
r5 = row.get("5日排名")
if pd.notna(fs) andfs >5000 and pd.notna(r5) andr5 <=10:
t.append("📈5日强")
d = row.get("强度差")
if pd.notna(d) and 1000< d <6500:
t.append("⚡差值优")
return " ".join(t)


df["标注"]= df.apply(tags_of, axis=1)

# 顶部指标
c1, c2, c3, c4 = st.columns(4)
c1.metric("板块总数", len(df))
c2.metric("🔥 日内强", int(df["标注"].str.contains("日内强").sum()))
c3.metric("📈 5日强", int(df["标注"].str.contains("5日强").sum()))
c4.metric("⚡ 差值优", int(df["标注"].str.contains("差值优").sum()))

st.divider()

only_hits = st.checkbox("只看命中至少一条标注的板块", value=True)
view = df[df["标注"] != ""] if only_hits elsedf

view = view.sort_values("今日排名", na_position="last")

# 让标注列高亮显示
def highlight_tags(col):
styles =[]
forvin col:
if "日内强" in str(v):
            styles.append("background-color:#ffd6d6;color:#b00")
elif "差值优" in str(v):
            styles.append("background-color:#fff3c4;color:#8a5a00")
elif "5日强" in str(v):
            styles.append("background-color:#d6f5d6;color:#075")
        else:
            styles.append("")
returnstyles


st.dataframe(
    view.style.apply(highlight_tags, subset=["标注"]),
    use_container_width=True,
    hide_index=True,
    column_config={
        "今日强度": st.column_config.NumberColumn(format="%.1f"),
        "昨日强度": st.column_config.NumberColumn(format="%.1f"),
        "强度差": st.column_config.NumberColumn(format="%.1f"),
        "5日累计强度": st.column_config.NumberColumn(format="%.1f"),
        "今日排名": st.column_config.NumberColumn(format="%d"),
        "5日排名": st.column_config.NumberColumn(format="%d"),
    },
)

st.caption("数据由 GitHub Actions 每个交易日收盘后更新；本应用只读取仓库中的 CSV，不联网抓取。")
