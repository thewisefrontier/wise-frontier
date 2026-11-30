# -*- coding: utf-8 -*-
"""2026-11-30 사용자 지시("진행해"): 질병 기사의 위키 사진이 묘비·지도·앨범 표지 등으로 엉뚱 → Pixabay 의료 사진 풀로 러프하게 교체.
바이러스 현미경 사진(wiki_ebola_virus*, mpox)은 괜찮아서 유지. 건마다 wait_wal_drain, 최대 100건.
실행: one_off_task.yml(script=one_off/replace_disease_images_20261130.py)."""
import os
import sys

import psycopg2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from db_write_guard import wait_wal_drain  # noqa: E402
import article_image as ai  # noqa: E402

POOL = ["vaccine injection syringe", "medical test laboratory sample", "doctor patient hospital",
        "virus test tube laboratory", "health worker protective suit"]
conn = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15)
conn.autocommit = True
cur = conn.cursor()
cur.execute(r"""select id, title_ko, image_url from articles
 where is_published and image_url like '%%/articles/%%'
   and title_ko ~ '에볼라|콜레라|엠폭스|뎅기|감염병|전염병|바이러스|홍역|독감|말라리아|결핵'
   and title_ko !~ '^\[주간'
   and image_url !~ 'wiki_ebola_virus|mpox|Mpox'
   and (image_url like '%%/wiki_%%' or image_url like '%%960px%%')
 order by id desc limit 100""")
rows = cur.fetchall()
print("대상", len(rows))
done = 0
for aid, title, old in rows:
    url = ai.fetch_seeded_pixabay_image(POOL, aid, "disease")
    if not url:
        print(aid, "사진 못 찾음")
        continue
    wait_wal_drain(cur)
    cur.execute("update articles set image_url=%s, image_credit=%s where id=%s and image_url=%s",
                (url, "이미지 출처: Pixabay (기사 내용과 직접 관련 없는 예시 이미지)", aid, old))
    done += cur.rowcount
    print(f"[교체] {aid} {title[:30]} | {old.split('/')[-1][:40]} → {url.split('/')[-1]}")
print("완료", done)
