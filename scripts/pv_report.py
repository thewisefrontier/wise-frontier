# -*- coding: utf-8 -*-
"""뉴스파이널 PV 일일 보고(GA4 직접 조회, 읽기 전용). 매일 팩트체크 루틴이 실행해 보고에 붙인다(2026-12-10 사용자 지시).

실행: python scripts/pv_report.py   (ga4-key.json, .env의 AIVEN_SERVICE_URI 필요)
출력: 어제 PV·방문자와 최근 7일 평균 대비, 유입 경로, 어제 많이 읽힌 기사 5개.
"""
import os
import sys

import psycopg2
import requests
from dotenv import load_dotenv
from google.auth.transport.requests import Request
from google.oauth2 import service_account

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
PROPERTY = os.getenv("GA4_PROPERTY_ID", "540507796")
sys.stdout.reconfigure(encoding="utf-8")


def report(token, body):
    r = requests.post(f"https://analyticsdata.googleapis.com/v1beta/properties/{PROPERTY}:runReport",
                      headers={"Authorization": f"Bearer {token}"}, json=body, timeout=60)
    r.raise_for_status()
    return [[d["value"] for d in row["dimensionValues"]] + [int(m["value"]) for m in row["metricValues"]]
            for row in r.json().get("rows", [])]


def main():
    cr = service_account.Credentials.from_service_account_file(
        os.path.join(ROOT, "ga4-key.json"), scopes=["https://www.googleapis.com/auth/analytics.readonly"])
    cr.refresh(Request())
    t = cr.token
    days = report(t, {"dateRanges": [{"startDate": "8daysAgo", "endDate": "yesterday"}],
                      "dimensions": [{"name": "date"}],
                      "metrics": [{"name": "screenPageViews"}, {"name": "activeUsers"}]})
    days = {d: (pv, u) for d, pv, u in days}
    keys = sorted(days)
    y = days.get(keys[-1], (0, 0)) if keys else (0, 0)
    prev = [days[k] for k in keys[:-1]] or [(0, 0)]
    avg_pv = sum(p for p, _ in prev) / len(prev)
    avg_u = sum(u for _, u in prev) / len(prev)
    print(f"어제({keys[-1] if keys else '-'}) PV {y[0]} · 방문자 {y[1]} (직전 7일 평균 PV {avg_pv:.0f} · 방문자 {avg_u:.0f})")
    ch = report(t, {"dateRanges": [{"startDate": "yesterday", "endDate": "yesterday"}],
                    "dimensions": [{"name": "sessionDefaultChannelGroup"}], "metrics": [{"name": "sessions"}]})
    print("유입(세션): " + (", ".join(f"{c} {n}" for c, n in sorted(ch, key=lambda x: -x[1])) or "없음"))
    top = report(t, {"dateRanges": [{"startDate": "yesterday", "endDate": "yesterday"}],
                     "dimensions": [{"name": "pagePath"}, {"name": "pagePathPlusQueryString"}],
                     "metrics": [{"name": "screenPageViews"}],
                     "dimensionFilter": {"filter": {"fieldName": "pagePath", "stringFilter": {"value": "/article"}}},
                     "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}], "limit": 5})
    ids = {}
    for _, q, n in top:
        aid = q.split("id=")[-1].split("&")[0] if "id=" in q else ""
        if aid.isdigit():
            ids[int(aid)] = ids.get(int(aid), 0) + n
    if ids:
        cur = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=30).cursor()
        cur.execute("select id, title_ko from articles where id = any(%s)", (list(ids),))
        titles = dict(cur.fetchall())
        print("어제 많이 읽힌 기사:")
        for aid, n in sorted(ids.items(), key=lambda x: -x[1]):
            print(f"  {n}회 · {titles.get(aid, '(삭제된 기사)')[:60]} (id={aid})")
    else:
        print("어제 기사 페이지 조회 없음")


if __name__ == "__main__":
    main()
