#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日内板块强度差值监控（Pydroid 3 / GitHub Actions 双端可用）。

高亮标注（三条独立，可同时命中）:
    [日内强] 今日强度排名 <= 10 且 今日强度 > 1500
    [5日强]  5日累计强度 > 5000 且 5日累计排名 <= top5d(默认10)
    [差值优] 1000 < (今日强度 - 昨日强度) < 6500
"""
import os
os.environ.setdefault("PYTHONHTTPSVERIFY", "0")   # Pydroid 3 必须先于 HTTPS

import argparse
import json
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kpl_client import KPLApiError, KPLClient                      # noqa: E402
from kpl_fetch import _client, _read_plate_list, _write_csv        # noqa: E402

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".strength_cache")


def _to_num(v) -> Optional[float]:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def _dash(day: str) -> str:
    s = str(day).replace("-", "")
    return f"{s[:4]}-{s[4:6]}-{s[6:]}" if len(s) == 8 else str(day)


def _cache_path(plate_id: str, day: str) -> str:
    return os.path.join(CACHE_DIR, f"{plate_id}_{day.replace('-', '')}.json")


def get_strength(c: KPLClient, plate_id: str, day: str,
                 use_cache: bool = True) -> Tuple[Optional[int], Optional[float]]:
    cp = _cache_path(plate_id, day)
    if use_cache and os.path.exists(cp):
        try:
            with open(cp, encoding="utf-8") as f:
                d = json.load(f)
            return d.get("rank"), d.get("strength")
        except Exception:
            pass
    rank = strength = None
    try:
        d = c.call("plate_history", PlateID=plate_id, Date=day)
        lst = d.get("List") or []
        rank = lst[0] if len(lst) > 0 else None
        strength = lst[1] if len(lst) > 1 else None
    except KPLApiError:
        pass
    r = _to_num(rank)
    rank = int(r) if r is not None else None
    strength = _to_num(strength)
    os.makedirs(CACHE_DIR, exist_ok=True)
    try:
        with open(cp, "w", encoding="utf-8") as f:
            json.dump({"rank": rank, "strength": strength}, f, ensure_ascii=False)
    except OSError:
        pass
    return rank, strength


def run(args) -> List[Dict[str, Any]]:
    c = _client(args)
    plates, list_enc = _read_plate_list(args.list)
    plate_list: List[Tuple[str, str]] = []
    for p in plates:
        pid = str(p.get("板块") or p.get("PlateID") or "").strip()
        name = str(p.get("题材") or p.get("名称") or "").strip()
        if pid:
            plate_list.append((pid, name))
    if args.limit:
        plate_list = plate_list[: args.limit]
    print(f"板块清单 {len(plate_list)} 个（编码 {list_enc}）| 限速 {c.cfg['sleep']}s/次")

    # 交易日序列
    kl = c.call("zs_kline", Type="d", st=max(15, args.days + 5))
    xs = [str(x) for x in (kl.get("x") or [])]
    if len(xs) < args.days + 1:
        raise SystemExit(f"K线序列只有 {len(xs)} 根，不足以取 {args.days} 日窗口")
    offset = getattr(args, "today_offset", 0) or 0
    today_s = xs[-1 - offset]
    yesterday_s = xs[-2 - offset]
    five_days_s = xs[-args.days - offset: len(xs) - offset]
    today, yesterday = _dash(today_s), _dash(yesterday_s)
    five_days = [_dash(x) for x in five_days_s]
    print(f"今日 {today} | 昨日 {yesterday} | {args.days}日窗口 {five_days[0]}~{five_days[-1]}")

    rows: List[Dict[str, Any]] = []
    for i, (pid, name) in enumerate(plate_list, 1):
        rank_today, str_today = get_strength(c, pid, today)
        _, str_yesterday = get_strength(c, pid, yesterday)
        five_sum = 0.0
        for dt in five_days:
            _, s = get_strength(c, pid, dt)
            if s is not None:
                five_sum += s
        diff = (str_today - str_yesterday) if (str_today is not None and str_yesterday is not None) else None
        rows.append({
            "板块ID": pid, "板块": name,
            "今日排名": rank_today, "今日强度": str_today,
            "昨日强度": str_yesterday, "强度差": diff,
            "5日累计强度": round(five_sum, 2) if five_sum else None,
        })
        if i % 10 == 0 or i == len(plate_list):
            print(f"  [{i}/{len(plate_list)}] 已抓取")

    # 日内前10：接口全局排名
    top10_today = {r["板块ID"] for r in rows
                   if isinstance(r["今日排名"], int) and r["今日排名"] <= 10}

    # 5日前N：本地集合内 5日累计强度降序
    ranked_5d = sorted([r for r in rows if isinstance(r["5日累计强度"], (int, float))],
                       key=lambda x: x["5日累计强度"], reverse=True)
    rank_map_5d = {r["板块ID"]: idx + 1 for idx, r in enumerate(ranked_5d)}
    top10_5d = set(list(rank_map_5d)[: args.top5d])
    for r in rows:                                   # ★ 写回 5日排名
        r["5日排名"] = rank_map_5d.get(r["板块ID"])

    # 打标
    def tags_of(r):
        t = []
        st = r["今日强度"]
        if r["板块ID"] in top10_today and isinstance(st, (int, float)) and st > 1500:
            t.append("日内强")
        fs = r["5日累计强度"]
        if isinstance(fs, (int, float)) and fs > 5000 and r["板块ID"] in top10_5d:
            t.append("5日强")
        d = r["强度差"]
        if isinstance(d, (int, float)) and 1000 < d < 6500:
            t.append("差值优")
        return t

    # 控制台高亮
    RED, GRN, YEL, RST = "\033[91m", "\033[92m", "\033[93m", "\033[0m"
    rows_view = sorted(rows, key=lambda x: (x["今日排名"] if isinstance(x["今日排名"], int) else 99999))
    print("\n" + "=" * 110)
    print(f"{'板块':<12}{'今日排名':>8}{'今日强度':>10}{'昨日强度':>10}"
          f"{'强度差':>10}{'5日累计':>10}{'5日排名':>8}  标注")
    print("-" * 110)
    for r in rows_view:
        tg = tags_of(r)
        if not tg:
            continue
        color = RED if "日内强" in tg else (YEL if "差值优" in tg else GRN)
        def f(v, w=10):
            if v is None:
                return f"{'—':>{w}}"
            return f"{v:>{w}.1f}" if isinstance(v, float) else f"{v:>{w}}"
        print(color + f"{r['板块'][:10]:<12}"
              f"{r['今日排名'] if r['今日排名'] is not None else '—':>8}"
              f"{f(r['今日强度'])}{f(r['昨日强度'])}{f(r['强度差'])}"
              f"{f(r['5日累计强度'])}{f(r.get('5日排名'), 8)}"
f"  {' '.join(tg)}" + RST)
print("=" * 110)

out_rows = []
for r in rows:
rr = dict(r)
rr["标注"] = " ".join(tags_of(r))
        out_rows.append(rr)
if args.out:
os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
_write_csv(args.out, out_rows, args.encoding)
hits = sum(1 for r in out_rows if r["标注"])
print(f"共{len(out_rows)}个板块，{hits}个命中至少一条标注。")
return out_rows


def main(argv=None):
ap = argparse.ArgumentParser(description="日内板块强度差值监控")
ap.add_argument("--config", help="kpl_config.json 路径")
ap.add_argument("--list", required=True, help="板块清单 CSV（需含 板块/题材 列）")
ap.add_argument("--out", help="输出 CSV 路径")
ap.add_argument("--days", type=int, default=5)
ap.add_argument("--top5d", type=int, default=10)
ap.add_argument("--limit", type=int)
ap.add_argument("--sleep", type=float)
ap.add_argument("--today-offset", type=int, default=0,
help="0=用最近交易日作今日；1=回退到上一交易日（当日 plate_history 未入库时用）")
ap.add_argument("--encoding", default="utf-8-sig", choices=["utf-8-sig", "gbk", "utf-8"])
ap.add_argument("-v", "--verbose", action="store_true")
ap.add_argument("--legacy-domain", action="store_true")
args = ap.parse_args(argv)
    run(args)
return 0


if __name__ == "__main__":
    sys.exit(main())
