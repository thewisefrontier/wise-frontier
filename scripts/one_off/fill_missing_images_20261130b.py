# -*- coding: utf-8 -*-
"""2026-11-30 사용자 지시: 사진 없는 스타트업 요약 2건 + 엠폭스 기사 1건을 Pixabay로 채운다.
요약(다이제스트)은 daily_digest.fetch_article_image(키워드→Pixabay), 일반 기사는 gemini_writer.fetch_article_image.
실행: one_off_task.yml(script=one_off/fill_missing_images_20261130b.py). DB 쓰기는 사진 빈 행 UPDATE뿐."""
import os
import sys

import psycopg2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from db_write_guard import wait_wal_drain  # noqa: E402
import article_image as ai  # noqa: E402
import gemini_writer as gw  # noqa: E402

DIGESTS = (330337, 329163)
OFFICE_KW = ["startup team working office", "business people working laptop", "company office team meeting", "coworkers working together office"]
ARTICLES = (329168,)

conn = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15)
conn.autocommit = True
cur = conn.cursor()
for aid in DIGESTS + ARTICLES:
    cur.execute("select title_ko, summary_ko, coalesce(image_url,''), subcategory from articles where id=%s", (aid,))
    row = cur.fetchone()
    if not row or row[2]:
        print(aid, "없음 또는 이미 사진 있음 — 건너뜀")
        continue
    if aid in DIGESTS:
        # 사용자 지시: 스타트업 요약은 "일하는 사람·회사" 같은 일반 이미지로 — 키워드 고정, 날짜별 seed로 다른 사진
        url = ai.fetch_seeded_pixabay_image(OFFICE_KW, 739000 + aid, f"{row[3]}_office")
        credit = "이미지 출처: Pixabay (기사 내용과 직접 관련 없는 예시 이미지)"
    else:
        url, credit = gw.fetch_article_image(row[0], row[1] or "", "")
    if not url:
        print(aid, "사진 못 찾음:", row[0][:40])
        continue
    wait_wal_drain(cur)
    cur.execute("update articles set image_url=%s, image_credit=%s where id=%s and coalesce(image_url,'')=''",
                (url, credit, aid))
    print(f"[채움] {aid} {row[0][:40]} → {url} | {credit}")
