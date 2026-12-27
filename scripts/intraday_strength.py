#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
os.environ.setdefault("PYTHONHTTPSVERIFY", "0")

import argparse
import json
import sys
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kpl_client import KPLApiError, KPLClient
from kpl_fetch import _client, _read_plate_list, _write_csv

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


def get_strength(c: KPLClient, plate_id: str, day: str, use_cache: bool = True):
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


def _tags_of(r: Dict[str, Any], top10_today, top10_5d) -> List[str]:
    t = []
    st = r.get("今日强度")
    if r.get("板块ID") in top10_today and isinstance(st, (int, float)) and st > 1500:
        t.append("日内强")
    fs = r.get("5日累计强度")
    if isinstance(fs, (int, float)) and fs > 5000 and r.get("板块ID") in top10_5d:
        t.append("5日强")
    d = r.get("强度差")
    if isinstance(d, (int, float)) and 1000 < d < 6500:
        t.append("差值优")
    return t


def run(args) -> List[Dict[str, Any]]:
    c = _client(args)
    plates, list_enc = _read_plate_list(args.list)

    plate_list: List[Tuple[str, str]] = []
    for p in plates:
        pid = str(p.get("板块") or p.get("PlateID") or "").strip()
        name = str(p.get("题材") or p.get("名称") or "").strip()
        if pid:
            plate_list.append((pid, name))

    if getattr(args, "limit", None):
        plate_list = plate_list[: args.limit]

    print(f"板块清单 {len(plate_list)} 个（编码 {list_enc}）")

    kl = c.call("zs_kline", Type="d", st=max(15, args.days + 5))
    xs = [str(x) for x in (kl.get("x") or [])]
    if len(xs) < args.days + 1:
        raise SystemExit("K线序列不足")

    offset = getattr(args, "today_offset", 0) or 0
    today_s = xs[-1 - offset]
    yesterday_s = xs[-2 - offset]
    five_days_s = xs[-args.days - offset: len(xs) - offset]

    today = _dash(today_s)
    yesterday = _dash(yesterday_s)
    five_days = [_dash(x) for x in five_days_s]

    rows: List[Dict[str, Any]] = []
    for i, (pid, name) in enumerate(plate_list, 1):
        rank_today, str_today = get_strength(c, pid, today)
        _, str_yesterday = get_strength(c, pid, yesterday)

        five_sum = 0.0
        for dt in five_days:
            _, s = get_strength(c, pid, dt)
            if s is not None:
                five_sum += s

        diff = None
        if str_today is not None and str_yesterday is not None:
            diff = str_today - str_yesterday

        rows.append({
            "板块ID": pid,
            "板块": name,
            "今日排名": rank_today,
            "今日强度": str_today,
            "昨日强度": str_yesterday,
            "强度差": diff,
            "5日累计强度": round(five_sum, 2) if five_sum else None,
        })
        if i % 10 == 0 or i == len(plate_list):
            print(f"[{i}/{len(plate_list)}] 已抓取")

    top10_today = {
        r["板块ID"] for r in rows
        if isinstance(r["今日排名"], int) and r["今日排名"] <= 10
    }

    ranked_5d = sorted(
        [r for r in rows if isinstance(r["5日累计强度"], (int, float))],
        key=lambda x: x["5日累计强度"],
        reverse=True,
    )
    rank_map_5d = {r["板块ID"]: idx + 1 for idx, r in enumerate(ranked_5d)}
    top10_5d = set(list(rank_map_5d)[: args.top5d])

    for r in rows:
        r["5日排名"] = rank_map_5d.get(r["板块ID"])

    out_rows = []
    for r in rows:
        rr = dict(r)
        rr["标注"] = " ".join(_tags_of(r, top10_today, top10_5d))
        out_rows.append(rr)

    if getattr(args, "out", None):
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        _write_csv(args.out, out_rows, args.encoding)

    return out_rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--list", required=True)
    ap.add_argument("--out")
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--top5d", type=int, default=10)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--sleep", type=float)
    ap.add_argument("--today-offset", type=int, default=0)
    ap.add_argument("--encoding", default="utf-8-sig")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--legacy-domain", action="store_true")
    args = ap.parse_args(argv)
    run(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())