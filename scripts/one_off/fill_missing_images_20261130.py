# -*- coding: utf-8 -*-
"""2026-11-30 사용자 지시: 사진 없는 발행 기사 8건을 Pixabay 경로로 채운다(위키미디어에 맞는 사진이 없던 기사).
fetch_article_image(제목, 본문, "", call_gemini) — 인물 검증(photo_subject_ok)과 Pixabay 필터를 그대로 탄다.
실행: one_off_task.yml(script=one_off/fill_missing_images_20261130.py) — Pixabay 키가 거기 있다.
DB 쓰기는 사진 비어 있는 기사 행 UPDATE뿐(건마다 wait_wal_drain)."""
import os
import sys

import psycopg2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from db_write_guard import wait_wal_drain  # noqa: E402
import gemini_writer as gw  # noqa: E402

IDS = (332929, 331661, 328018, 328795, 326446, 329168, 327393, 327392)

conn = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15)
conn.autocommit = True
cur = conn.cursor()
for aid in IDS:
    cur.execute("select title_ko, summary_ko, coalesce(image_url,'') from articles where id=%s", (aid,))
    row = cur.fetchone()
    if not row or row[2]:
        print(aid, "없음 또는 이미 사진 있음 — 건너뜀")
        continue
    url, credit = gw.fetch_article_image(row[0], row[1] or "", "")
    if not url:
        print(aid, "사진 못 찾음:", row[0][:40])
        continue
    wait_wal_drain(cur)
    cur.execute("update articles set image_url=%s, image_credit=%s where id=%s and coalesce(image_url,'')=''",
                (url, credit, aid))
    print(f"[채움] {aid} {row[0][:40]} → {url} | {credit}")
