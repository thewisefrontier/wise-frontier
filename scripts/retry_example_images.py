# -*- coding: utf-8 -*-
"""'예시 이미지(Pixabay)'로 나간 인물 기사의 사진을 며칠 뒤 위키백과·커먼즈에서 다시 찾아 교체한다.

배경(2026-12-13 #342140 미스 프랑스): 막 뽑힌 우승자는 위키 문서에 대표 사진이 없어 Pixabay 일반 사진이 붙었다.
며칠 뒤 커먼즈에 사진이 올라오는 경우가 있어 한 번 더 찾는다(사용자 승인).

안전장치:
- 대상: 발행 1~7일 된 기사 중 image_credit이 예시 이미지 면책 문구인 것. 하루 1회(update_log의 재시도 기록으로 판정), 최대 MAX_TRIES회.
- 교체 조건: 기사 중심 인물 영문명이 기사에 실제로 나오고(photo_subject_ok), 위키백과 문서 대표 사진(wikipedia_lead_file)이 있으며
  커먼즈 라이선스 검사(fetch_wikimedia_image)를 통과한 사진만. 인물이 아니거나 못 찾으면 그대로 둔다.
- Gemini 호출은 실행당 MAX_PER_RUN건(후보 중 최근 것부터). DB 쓰기는 기사 1행씩 wait_wal_drain 후(aiven-db 규칙).
"""
import json
import os
import sys
from datetime import datetime, timedelta

import psycopg2

from article_image import (credit_with_subject, fetch_wikimedia_image, parse_person_and_keywords, photo_subject_ok, wikipedia_lead_file)
from db_write_guard import wait_wal_drain
from image_store import store_image

EXAMPLE_MARK = "기사 내용과 직접 관련 없는 예시 이미지"
MIN_AGE_DAYS, MAX_AGE_DAYS = 1, 7
MAX_TRIES = 6
MAX_PER_RUN = 15
NOTE_PREFIX = "예시 이미지 재시도"


def _prompt(title: str, body: str) -> str:
    return f"""아래 뉴스 기사의 중심 인물 1명을 한 줄로 답하세요.
"인물: " 뒤에 영문 이름(위키백과 표기)과 " | " 뒤에 직업 영문 한 단어(예: "인물: Aaron Pierre | actor"). 특정 인물이 중심이 아니면 "인물: 없음".

제목: {title}
본문 앞부분: {(body or '')[:400]}"""


def tries_and_last(log) -> tuple:
    notes = [e for e in (log or []) if str(e.get("note", "")).startswith(NOTE_PREFIX)]
    return len(notes), (notes[-1].get("timestamp", "")[:10] if notes else "")


def find_photo(title: str, body: str, call_gemini_fn):
    """(image_url, credit, name) 또는 None. 인물 사진이 확실할 때만."""
    kw = call_gemini_fn(_prompt(title, body), max_tokens=40, start_tier=4)
    person, _ = parse_person_and_keywords(kw or "")
    name, _, occ = person.partition("|")
    if not name or not photo_subject_ok(name, f"{title}\n{body}"):
        return None
    lead = wikipedia_lead_file(name, occ)
    if not lead:
        return None
    url, credit = fetch_wikimedia_image(name, file_title=lead)
    if not url:
        return None
    return (store_image(url, key_hint=f"wiki_{name}") or url), credit_with_subject(credit or "", name), name


def run(dry_run: bool = False):
    from gemini_writer import call_gemini
    now = datetime.utcnow() + timedelta(hours=9)
    lo = (now - timedelta(days=MAX_AGE_DAYS)).strftime("%Y-%m-%d %H:%M")
    hi = (now - timedelta(days=MIN_AGE_DAYS)).strftime("%Y-%m-%d %H:%M")
    conn = psycopg2.connect(os.environ["AIVEN_SERVICE_URI"], connect_timeout=15)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("""select id, title_ko, summary_ko, update_log from articles
                   where is_published and image_credit like %s and created_at between %s and %s
                   order by id desc limit 200""", (f"%{EXAMPLE_MARK}%", lo, hi))
    today, done, calls = now.strftime("%Y-%m-%d"), 0, 0
    for aid, title, body, log in cur.fetchall():
        n, last = tries_and_last(log)
        if n >= MAX_TRIES or last == today:
            continue
        if calls >= MAX_PER_RUN:
            break
        calls += 1
        found = find_photo(title or "", body or "", call_gemini)
        note = {"timestamp": now.strftime("%Y-%m-%d %H:%M"),
                "note": f"{NOTE_PREFIX} {n + 1}/{MAX_TRIES}: " + (f"{found[2]} 위키 사진으로 교체" if found else "적합한 인물 사진 없음")}
        print(f"  #{aid} {title[:30]} → {note['note']}")
        if dry_run:
            continue
        wait_wal_drain(cur)
        if found:
            cur.execute("update articles set image_url=%s, image_credit=%s, update_log=%s where id=%s",
                        (found[0], found[1], json.dumps((log or []) + [note], ensure_ascii=False), aid))
            done += 1
        else:
            cur.execute("update articles set update_log=%s where id=%s",
                        (json.dumps((log or []) + [note], ensure_ascii=False), aid))
    print(f"[예시 이미지 재시도] 시도 {calls}건 / 교체 {done}건")


if __name__ == "__main__":
    run(dry_run="--dry" in sys.argv)
