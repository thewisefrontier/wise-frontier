# -*- coding: utf-8 -*-
"""매달 1회 Aiven 테이블 재정리(VACUUM FULL) — PC 작업 스케줄러 NewsFinal-DB-VacuumFull(매월 1일 03:30).

2026-12-08: 디스크 60%. 행을 지워도 DB는 빈 자리를 재사용할 뿐 디스크를 돌려주지 않아 매일 넣고 지우는
테이블(원자재 등)이 실제 데이터의 2배 가까이 부풀어 있었다(사용자: "매달 자동 재정리도 붙여줘").
PC에서 도는 이유: 디스크 사용률(AIVEN_API_TOKEN, .env)과 Actions 실행 여부(gh)를 봐야 해서.

안전장치(rules/aiven-db.md):
- Actions 작업이 돌면 최대 10분 기다리고, 잠금은 5초 안에 못 얻으면 포기 후 재시도 → 파이프라인을 줄 세우지 않음.
- 디스크 여유가 테이블 크기의 2배 미만이면 그 테이블은 건너뜀. 테이블마다 wait_wal_drain()으로 WAL 배출 대기.
- articles는 본문 검색 색인 재생성이 필요해 여기서 다루지 않음(사용자 승인 별도).
수동 실행: python scripts/db_vacuum_full.py [테이블 ...]
"""
import json
import os
import subprocess
import sys
import time

import psycopg2
from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db_write_guard import aiven_disk_percent, wait_wal_drain  # noqa: E402

GH = r"C:\Program Files\GitHub CLI\gh.exe"
DISK_MB = 1024
# 2026-12-09: rss_raw_queue는 재정리(55→42MB) 하루 만에 56MB로 복귀 — 매일 수만 행을 넣고 지우는 테이블(raw_candidates 포함)은
# 부푼 크기가 평형 상태라 재정리 효과가 없다. 천천히 쌓이는 수정 이력만 대상(31→19MB, 1초).
TABLES = sys.argv[1:] or ["article_revisions"]


def busy():
    out = subprocess.run([GH, "run", "list", "-R", "thewisefrontier/wise-frontier", "--status", "in_progress",
                          "--json", "name", "-L", "20"], capture_output=True, text=True, encoding="utf-8").stdout
    return [r["name"] for r in json.loads(out or "[]")]


def main():
    c = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=30)
    c.autocommit = True
    cur = c.cursor()
    cur.execute("set lock_timeout='5s'")

    def size(t):
        cur.execute("select pg_total_relation_size(%s)", (t,))
        return cur.fetchone()[0] // 2**20

    print(time.strftime("%F %T"), "시작 디스크", aiven_disk_percent(), flush=True)
    for t in TABLES:
        wait_wal_drain(cur)
        before, disk = size(t), aiven_disk_percent()
        if disk is None or (100 - disk) / 100 * DISK_MB < 2 * before:
            print(f"{t}: 건너뜀 — 디스크 {disk}%, 테이블 {before}MB(여유 2배 미만이거나 확인 불가)", flush=True)
            continue
        for i in range(120):  # 최대 약 2시간
            b = busy() if i < 10 else None
            # 2026-12-08 첫 실행: 밤에도 Actions 작업이 거의 쉬지 않아 2시간 내내 대기만 하다 포기했다. 재정리 자체는
            # 수 초(rss_raw_queue 55MB 3초)라 10분 기다린 뒤엔 잠금 5초 제한만 믿고 진행한다.
            if b:
                print(f"  {t}: 작업 실행 중 {b} — 60초 대기", flush=True)
                time.sleep(60)
                continue
            try:
                s = time.time()
                cur.execute(f"vacuum full {t}")
                break
            except psycopg2.errors.LockNotAvailable:
                print(f"  {t}: 잠금 못 얻음 — 60초 뒤 재시도", flush=True)
                time.sleep(60)
        else:
            print(f"{t}: 포기(계속 바쁨)", flush=True)
            continue
        print(f"{t}: {before}MB → {size(t)}MB ({time.time() - s:.0f}초)", flush=True)
        wait_wal_drain(cur)
        print("  디스크", aiven_disk_percent(), flush=True)
    c.close()


if __name__ == "__main__":
    main()
