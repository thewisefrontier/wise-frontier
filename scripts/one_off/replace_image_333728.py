# -*- coding: utf-8 -*-
"""2026-11-30 사용자 제보: id=333728 에볼라 기사 사진이 영문 추이 그래프라 애매 → Pixabay 의료진 사진으로 교체.
실행: one_off_task.yml(script=one_off/replace_image_333728.py). DB 쓰기는 이 행 1건 UPDATE."""
import os
import sys

import psycopg2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from db_write_guard import wait_wal_drain  # noqa: E402
import article_image as ai  # noqa: E402

KW = ["ebola medical staff protective suit", "hospital isolation ward doctors protective", "health workers protective suit epidemic", "virus outbreak medical team"]
AID = 333728
conn = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15)
conn.autocommit = True
cur = conn.cursor()
url = ai.fetch_seeded_pixabay_image(KW, 733728, "ebola_staff")
if not url:
    print("사진 못 찾음")
    sys.exit(0)
credit = "이미지 출처: Pixabay"
wait_wal_drain(cur)
cur.execute("update articles set image_url=%s, image_credit=%s where id=%s and image_url like %s",
            (url, credit, AID, "%wiki_ebola_outbreak_in_drc%"))
print(cur.rowcount, url)
