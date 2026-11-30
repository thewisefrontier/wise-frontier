# -*- coding: utf-8 -*-
"""2026-11-30 사용자: 333728 방호복 마네킹 사진이 별로 → 백신·검사 계열로 재선정(1건 UPDATE)."""
import os, sys
import psycopg2
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from db_write_guard import wait_wal_drain  # noqa: E402
import article_image as ai  # noqa: E402

conn = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15)
conn.autocommit = True
cur = conn.cursor()
url = ai.fetch_seeded_pixabay_image(["doctor vaccine injection patient", "nurse blood test sample"], 7, "ebola_vax")
if not url:
    print("사진 못 찾음"); sys.exit(0)
wait_wal_drain(cur)
cur.execute("update articles set image_url=%s where id=333728 and image_url like %s", (url, "%ebola_staff_pid4799304%"))
print(cur.rowcount, url)
