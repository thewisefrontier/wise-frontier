"""
db.py — Supabase REST API 버전
기존 SQLite 인터페이스를 그대로 유지하면서 내부를 Supabase REST API로 교체
IPv6 문제 없이 HTTP로 동작
"""

import os
import re
import time
import threading
import requests
import psycopg2
from psycopg2.extras import Json
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

load_dotenv()

# 2026-09-22: 이 모듈이 프로젝트에서 가장 널리 쓰이는 공유 DB 헬퍼라, 다른
# 곳(export_articles.py, gemini_writer.py)에서 발견된 것과 같은 유형의
# 일시적 connection reset 실패에 똑같이 노출돼 있다 — 재시도 세션으로 교체.
# queue_insert_bulk()의 기존 이분 재시도(PGRST102 등 응답 자체의 실패 처리)와는
# 겹치지 않고 상호보완적(이쪽은 요청 자체가 끊기는 전송 계층 문제를 먼저 흡수).
from http_retry import get_session
requests = get_session()

KST = timezone(timedelta(hours=9))

def now_kst() -> datetime:
    """GitHub Actions 러너(UTC)와 무관하게 정확한 KST 현재시각 반환"""
    return datetime.now(timezone.utc).astimezone(KST)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")

def _headers():
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        # 2026-09-23: representation이 기본이었을 땐 PATCH/DELETE마다 full_text까지
        # 든 행 전체를 돌려받아 Supabase 무료 이그레스(5GB)를 넘겼다. 본문이 필요한
        # 호출부는 각자 Prefer를 덮어쓴다(GET은 이 값과 무관).
        "Prefer": "return=minimal",
    }

def _url(table="articles"):
    return f"{SUPABASE_URL}/rest/v1/{table}"


def init_db():
    """하위 호환용 — Supabase 전환 완료로 실제 동작 없음"""
    pass


# ── Aiven 이중 쓰기(미러) — 2026-09-24 ──────────────────────────────
# Supabase egress 초과 대응으로 준비해둔 Aiven 스탠바이(docs/DB_STANDBY.md)에
# articles 신규/변경분을 실시간으로 함께 적재한다. Supabase가 여전히 원본
# (source of truth)이고, 이건 어디까지나 best-effort 미러 — AIVEN_SERVICE_URI가
# 없거나 Aiven 쪽이 일시적으로 안 받아줘도(무료 플랜 자원 제약, 2026-09-24
# 대량 이전 때 실측) 메인 Supabase 흐름은 절대 막지 않는다. rss_raw_queue처럼
# 계속 삭제되는 임시 작업열은 대상에서 뺐다 — Aiven 쪽 id가 Supabase와
# 달라질 수 있어 나중에 삭제/실패 표시를 id로 미러링하면 엉뚱한 행을
# 건드릴 위험이 있다(link로 다시 조회해야 안전한데, 지금은 범위 밖).
AIVEN_SERVICE_URI = os.getenv("AIVEN_SERVICE_URI", "")
_aiven_conn = None
# ⚠️ 2026-09-24 발견: insert_article()이 rss_processor.py의 ThreadPoolExecutor
# (PROCESS_WORKERS=10)에서 동시에 호출되는데, _mirror()가 전역 커넥션 하나를
# 락 없이 공유했다. psycopg2는 커넥션 자체는 스레드 간 공유가 되지만 동시
# execute()는 내부적으로 직렬화될 뿐이라 오염은 안 나도, 그 직렬화 대기가
# 그대로 각 워커 스레드를 막는다 — 여기에 statement_timeout까지 없어서
# Aiven 무료 플랜이 느려지는 순간(이미 대량 이전 때 실측) 워커 10개가
# 전부 그 느린 쿼리 하나를 기다리며 멈출 수 있었다. 오늘 아침 고친 RSS
# 처리 속도를 이 미러 기능이 조용히 다시 깎아먹을 뻔한 것 — 락으로 명시적
# 직렬화하고, statement_timeout으로 한 번의 느린 쿼리가 잡아먹는 시간의
# 상한을 둔다(그래도 넘으면 그 건만 실패 처리하고 계속 진행).
_aiven_lock = threading.Lock()
AIVEN_STATEMENT_TIMEOUT_MS = 3000


def _aiven_conn_get():
    global _aiven_conn
    # 2026-10-20 Supabase 이탈 후엔 Aiven이 원본(.github/actions/aiven-postgrest가 켬) — 미러가
    # 같은 행을 또 쓰고 Aiven 연결(무료 20개)까지 하나 더 잡아먹으므로 끈다.
    if not AIVEN_SERVICE_URI or os.getenv("AIVEN_IS_PRIMARY"):
        return None
    try:
        if _aiven_conn is None or _aiven_conn.closed:
            _aiven_conn = psycopg2.connect(
                AIVEN_SERVICE_URI, connect_timeout=5,
                options=f"-c statement_timeout={AIVEN_STATEMENT_TIMEOUT_MS}",
            )
            _aiven_conn.autocommit = True
        return _aiven_conn
    except Exception as e:
        print(f"  [WARN] Aiven 미러 연결 실패: {e}")
        _aiven_conn = None
        return None


def _mirror(sql: str, params: tuple = ()):
    """Aiven에 best-effort로 반영. 실패해도 예외를 밖으로 던지지 않는다 —
    호출부(Supabase 기준 메인 흐름)는 이 함수가 무슨 일을 하는지 몰라도 된다.
    호출부가 여러 스레드에서 동시에 부를 수 있어 락으로 직렬화한다."""
    global _aiven_conn
    with _aiven_lock:
        conn = _aiven_conn_get()
        if conn is None:
            return
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
        except Exception as e:
            print(f"  [WARN] Aiven 미러 실패: {e}")
            try:
                conn.close()
            except Exception:
                pass
            _aiven_conn = None



# 2026-09-24: 발행 기사(articles, is_published=true)의 "최초 저장"은
# article_store._mirror_final_article()이 미러링하지만, 그 뒤 벌어지는
# 수정(클러스터에 새 소스가 붙어 본문이 갱신되는 update_article, 트렌드
# 기사에 새 전개를 이어붙이는 merge_trend_article 등)은 안 따라가고 있었다
# (사용자 지적: "지금 정확히 백업하는 게 어떤거야?"). PostgREST PATCH를
# 부르는 모든 writer 함수가 각자 이 헬퍼로 같은 필드를 Aiven에도 반영한다.
_AIVEN_ARTICLES_COLUMNS = {
    "id", "title_en", "title_ko", "summary_en", "summary_ko", "url", "source",
    "category", "subcategory", "region", "country", "country_flag", "score",
    "created_at", "sent_telegram", "posted_blog", "full_text", "countries",
    "is_published", "image_url", "view_count", "first_published_at", "update_log",
    "byline", "company_scanned", "dedup_reviewed", "is_travel", "summary_3lines",
    "investment_idea", "source_published_at", "source_data", "image_credit",
    "continuation_of_id", "summary_3lines_en", "investment_idea_en", "noindex",
}
_AIVEN_JSON_COLUMNS = {"update_log", "source_data"}


def mirror_article_update(article_id: int, fields: dict) -> None:
    """발행 기사 수정을 Aiven에도 반영한다. 원자재(raw_candidates)나 미발행
    기사는 애초에 Aiven에 없으므로 ON CONFLICT 대신 존재하는 행만 건드리는
    평범한 UPDATE — 없는 id면 0행 영향으로 조용히 무해하게 끝난다."""
    from psycopg2.extras import Json
    cols = [c for c in fields if c in _AIVEN_ARTICLES_COLUMNS and c != "id"]
    if not cols or not article_id:
        return
    set_clause = ",".join(f"{c}=%s" for c in cols)
    values = tuple(Json(fields[c]) if c in _AIVEN_JSON_COLUMNS and fields[c] is not None else fields[c] for c in cols)
    _mirror(f"UPDATE articles SET {set_clause} WHERE id = %s", values + (article_id,))


def is_url_exists(url: str, table: str = "articles") -> bool:
    res = requests.get(
        _url(table),
        headers=_headers(),
        params={"select": "id", "url": f"eq.{url}", "limit": "1"},
        timeout=10
    )
    if res.status_code in (200, 206):
        return len(res.json()) > 0
    return False


def existing_urls(urls: list, chunk: int = 50) -> set:
    """urls 중 articles에 이미 있는 것만 집합으로 반환 — 항목마다 is_url_exists()를
    따로 부르면(왕복 1회씩) 소스당 최대 5개, 1200+소스에서 실측 초당 1건 수준으로
    병목이 됐다(2026-09-22, rss_collector.py 최초 실전 시험: 13분에 689건). 대신 배치
    전체를 IN 쿼리로 묶되, GET 쿼리스트링 길이 상한(게이트웨이 통상 8~16KB)을 피하려
    chunk개씩 나눠 보낸다."""
    found = set()
    for i in range(0, len(urls), chunk):
        part = urls[i:i + chunk]
        quoted = ",".join(f'"{u}"' for u in part)
        res = requests.get(
            _url(), headers=_headers(),
            params={"select": "url", "url": f"in.({quoted})"}, timeout=10,
        )
        if res.status_code in (200, 206):
            found.update(r["url"] for r in res.json())
    return found


def _raw_url():
    return _url("raw_candidates")


def existing_raw_urls(urls: list, chunk: int = 50) -> set:
    """existing_urls()와 동일하되 raw_candidates 대상 — 원자재 링크가 이미
    후보 풀에 있는지 확인할 때 쓴다(2026-09-24 원자재 전용 테이블 분리)."""
    found = set()
    for i in range(0, len(urls), chunk):
        part = urls[i:i + chunk]
        quoted = ",".join(f'"{u}"' for u in part)
        res = requests.get(
            _raw_url(), headers=_headers(),
            params={"select": "url", "url": f"in.({quoted})"}, timeout=10,
        )
        if res.status_code in (200, 206):
            found.update(r["url"] for r in res.json())
        else:  # 2026-12-11: 실패를 빈 결과로 삼키면 중복 행이 전부 재처리된다 — 최소한 보이게
            print(f"[db] existing_raw_urls HTTP {res.status_code}: {res.text[:120]}")
    return found


def insert_raw_candidate(
    title_en, title_ko, summary_en, summary_ko, url, source, category, subcategory,
    region, country, score=0, full_text="", source_published_at=None,
    source_data=None, image_url=None, image_credit=None, sent_telegram=0,
) -> int:
    """클러스터링 후보(원자재) 전용 삽입 — 2026-09-24 신설.

    예전엔 db.insert_article()(발행 기사와 같은 30여 컬럼짜리 articles 스키마)에
    is_published=False로 넣었다. 실제로는 이 함수를 부르는 7개 수집기 전부가
    is_published=True를 쓴 적이 한 번도 없어(확인함) db.insert_article()은
    사실상 전량 원자재 전용 함수였다 — 그런데도 발행 기사용 무거운 스키마의
    행당 오버헤드(byline·investment_idea·update_log 등 미사용 컬럼)를 하루
    6만 건 넘게 그대로 지고 있었다(발행 전환율 약 0.06% — 실측). raw_candidates는
    클러스터링에 실제 쓰는 컬럼만 남긴 좁은 테이블이다. Aiven에는 미러링하지
    않는다 — 이 볼륨을 그대로 미러링하면 Aiven 무료 1GB도 며칠 안에 찬다."""
    payload = {
        "title_en": title_en or "", "title_ko": title_ko,
        "summary_en": summary_en, "summary_ko": summary_ko,
        "url": url, "source": source, "category": category, "subcategory": subcategory,
        "region": region, "country": country, "score": score,
        "full_text": full_text or None,
        "created_at": now_kst().strftime("%Y-%m-%d %H:%M"),
        "sent_telegram": sent_telegram,
    }
    if source_published_at:
        payload["source_published_at"] = source_published_at
    if source_data:
        payload["source_data"] = source_data
    if image_url:
        payload["image_url"] = image_url
    if image_credit:
        payload["image_credit"] = image_credit
    headers = {**_headers(), "Prefer": "resolution=ignore-duplicates,return=representation"}
    res = requests.post(_raw_url() + "?select=id", headers=headers, json=payload, timeout=15)
    if res.status_code in (200, 201):
        data = res.json()
        return data[0].get("id", -1) if data else -1
    elif res.status_code == 409:
        return -1  # 중복
    print(f"[db] insert_raw_candidate HTTP {res.status_code}: {res.text[:120]}")
    return -1


def insert_article(
    title_en, title_ko, summary_en, summary_ko,
    url, source, category, subcategory, region, country, country_flag, score,
    full_text="", countries=None, is_published=False, source_published_at=None,
    source_data=None, image_url=None, image_credit=None, sent_telegram=0,
) -> int:
    payload = {
        "title_en": title_en or "",
        "title_ko": title_ko,
        "summary_en": summary_en,
        "summary_ko": summary_ko,
        "url": url,
        "source": source,
        "category": category,
        "subcategory": subcategory,
        "region": region,
        "country": country,
        "country_flag": country_flag,
        "score": score,
        "full_text": full_text or None,
        "countries": ([country] + [c for c in (countries or []) if c and c != country]) if country else (countries or None),
        "is_published": is_published,
        "created_at": now_kst().strftime("%Y-%m-%d %H:%M"),
        "sent_telegram": sent_telegram,
        "posted_blog": 0,
    }
    # 원문(RSS) 발행일 — 값이 있을 때만 실어 기존 동작에 영향 없게 한다
    if source_published_at:
        payload["source_published_at"] = source_published_at
    # RSS 원문 태그(<category> 등) — 트렌드 중복판정에서 country 대신/보조로
    # 쓸 수 있게 원문 그대로 보존한다(2026-09-08, gemini_summarizer.py 참고).
    if source_data:
        payload["source_data"] = source_data
    # 대표 이미지 — 수집 단계에서 이미 이미지를 구한 수집기(domestic_kr_fetcher.py
    # 등)만 채운다. 값이 없을 때만 실어 기존 동작(발행 단계에서 gemini_writer.py가
    # 채우는 흐름)에 영향 없게 한다.
    if image_url:
        payload["image_url"] = image_url
    if image_credit:
        payload["image_credit"] = image_credit
    headers = {**_headers(), "Prefer": "resolution=ignore-duplicates,return=representation"}
    res = requests.post(_url() + "?select=id", headers=headers, json=payload, timeout=15)
    if res.status_code in (200, 201):
        data = res.json()
        if data:
            aid = data[0].get("id", -1)
            # ⚠️ 2026-09-24: 처음엔 발행 여부와 무관하게 매 호출 미러링했다. 그런데
            # 이 함수(db.insert_article)는 원자재 수집기(rss_processor.py 등)가
            # is_published=False로 하루 6만 건 넘게 부르는 함수다(실측 — "저장은
            # 전량, 발송은 선별" 구조 전환 이후) — 그대로 두면 Aiven 무료 1GB를
            # 며칠 안에 채운다. Aiven은 "발행된 사이트 콘텐츠"의 재해복구용
            # 스탠바이가 목적이라(docs/DB_STANDBY.md) 원자재는 애초에 대상이
            # 아니다. 발행된 것만 미러링한다.
            if aid != -1 and payload.get("is_published"):
                # Aiven 쪽도 같은 id를 명시적으로 써서 넣는다 — 나중에 article_id로
                # 참조하는 자식 테이블(article_keywords 등)을 미러링할 때도 두 DB의
                # id가 일치해야 하기 때문(Aiven 자체 시퀀스에 맡기면 값이 어긋난다).
                _mirror(
                    """INSERT INTO articles
                       (id, title_en, title_ko, summary_en, summary_ko, url, source, category,
                        subcategory, region, country, country_flag, score, full_text, countries,
                        is_published, created_at, sent_telegram, posted_blog,
                        source_published_at, source_data, image_url, image_credit)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (id) DO NOTHING""",
                    (
                        aid, payload["title_en"], payload.get("title_ko"), payload.get("summary_en"),
                        payload.get("summary_ko"), payload["url"], payload.get("source"), payload.get("category"),
                        payload.get("subcategory"), payload.get("region"), payload.get("country"),
                        payload.get("country_flag"), payload.get("score"), payload.get("full_text"),
                        payload.get("countries"), payload.get("is_published"), payload.get("created_at"),
                        payload.get("sent_telegram"), payload.get("posted_blog"),
                        payload.get("source_published_at"),
                        Json(payload["source_data"]) if payload.get("source_data") else None,
                        payload.get("image_url"), payload.get("image_credit"),
                    ),
                )
            return aid
    elif res.status_code == 409:
        return -1  # 중복
    return -1


def mark_sent_telegram(article_id: int):
    res = requests.patch(
        f"{_url()}?id=eq.{article_id}",
        headers=_headers(),
        json={"sent_telegram": 1},
        timeout=10
    )
    ok = res.status_code in (200, 204)
    if ok:
        _mirror("UPDATE articles SET sent_telegram = 1 WHERE id = %s", (article_id,))
    return ok


def mark_posted_blog(article_id: int):
    res = requests.patch(
        f"{_url()}?id=eq.{article_id}",
        headers=_headers(),
        json={"posted_blog": 1},
        timeout=10
    )
    ok = res.status_code in (200, 204)
    if ok:
        _mirror("UPDATE articles SET posted_blog = 1 WHERE id = %s", (article_id,))
    return ok


def get_top_articles(date: str = None, limit: int = 10, region: str = None) -> list:
    if date is None:
        date = now_kst().strftime("%Y-%m-%d")
    params = {
        "select": "*",
        "sent_telegram": "eq.1",
        "created_at": f"like.{date}%",
        "order": "score.desc",
        "limit": str(limit),
    }
    if region:
        params["region"] = f"eq.{region}"
    res = requests.get(_url(), headers=_headers(), params=params, timeout=15)
    if res.status_code in (200, 206):
        return res.json()
    return []


def get_articles_by_country(country: str, limit: int = 5) -> list:
    res = requests.get(
        _url(),
        headers=_headers(),
        params={
            "select": "*",
            "country": f"eq.{country}",
            "sent_telegram": "eq.1",
            "order": "created_at.desc",
            "limit": str(limit),
        },
        timeout=15
    )
    if res.status_code in (200, 206):
        return res.json()
    return []


def get_articles_by_region(region: str, limit: int = 10) -> list:
    res = requests.get(
        _url(),
        headers=_headers(),
        params={
            "select": "*",
            "region": f"eq.{region}",
            "sent_telegram": "eq.1",
            "order": "created_at.desc",
            "limit": str(limit),
        },
        timeout=15
    )
    if res.status_code in (200, 206):
        return res.json()
    return []


def get_unposted_articles(limit: int = 10) -> list:
    res = requests.get(
        _url(),
        headers=_headers(),
        params={
            "select": "*",
            "sent_telegram": "eq.1",
            "posted_blog": "eq.0",
            "order": "score.desc",
            "limit": str(limit),
        },
        timeout=15
    )
    if res.status_code in (200, 206):
        return res.json()
    return []


# ── RSS 소스 자동 관리 (2026-09-22) ──────────────────────────────────
# 소스 건강 상태(연속 실패·마지막 정상 응답 시각)를 rss_sources 테이블 자체에 남겨
# 어드민에서 보고 SQL로 조회할 수 있게 한다(이전엔 로컬 data/state.json에만 있어서
# 안 보였다). rss_collector.py가 실행 하나당 한 번의 배치 UPSERT로만 갱신한다
# (개별 소스마다 UPDATE를 부르면 queue_insert 초기 버전과 같은 병목이 재발한다).

def load_rss_with_health() -> list:
    """활성 소스 + 건강 컬럼(연속실패 등)을 페이지네이션으로 전량 로드."""
    sources, offset, page = [], 0, 1000
    while True:
        res = requests.get(
            _url("rss_sources"), headers=_headers(),
            params={"select": "id,name,category,subcategory,url,consecutive_fails",
                    "is_active": "eq.true", "order": "id.asc",
                    "limit": str(page), "offset": str(offset)},
            timeout=15,
        )
        res.raise_for_status()
        batch = res.json()
        sources.extend(batch)
        if len(batch) < page:
            break
        offset += page
    return sources


def _bulk_upsert_sources(rows: list, headers: dict) -> int:
    """rows는 이미 전부 같은 키 집합이어야 한다(PGRST102, queue_insert_bulk와 동일 함정).
    호출부가 outcome 종류별로 나눠 불러 이 조건을 보장한다."""
    updated = 0
    for i in range(0, len(rows), 200):
        chunk = rows[i:i + 200]
        if not chunk:
            continue
        res = requests.post(f'{_url("rss_sources")}?on_conflict=id', headers=headers, json=chunk, timeout=30)
        if res.status_code in (200, 201, 204):
            updated += len(chunk)
        else:
            print(f"  [WARN] update_source_health 실패 status={res.status_code} 건수={len(chunk)} body={res.text[:200]}")
    return updated


def is_protected_source(s: dict) -> bool:
    """자동 비활성화(연속 실패) 대상에서 제외할 소스. 구글뉴스 검색·주제 피드는 사용자가 '주요 소스'로 지정
    (2026-09-28 "구글 RSS는 주요한 소스니까 잘리지 않도록") — 구글이 일시적으로 요청을 막아도(429/503) 20회
    연속 실패로 꺼지면 다시 켤 때까지 수집이 끊긴다. 실패 횟수는 계속 기록하되 끄지는 않는다."""
    name = (s.get("name") or "").lower()
    return "구글뉴스" in name or "google news" in name or "news.google.com" in (s.get("url") or "")


def update_source_health(outcomes: dict, fail_threshold: int) -> dict:
    """outcomes: {source_id: 'ok'|'fail'|'too_old'}. 배치 UPSERT로 반영하고
    연속 실패가 fail_threshold를 넘긴 소스는 is_active=false로 자동 비활성화한다.
    반환값: {"updated": n, "deactivated": [id, ...]}.

    ⚠️ outcome 종류별로 UPSERT를 따로 보낸다(같은 요청 안 행끼리 키 집합이 달라지면
    PostgREST가 통째로 거부한다 — PGRST102, queue_insert_bulk와 같은 함정). "값이
    없으면 None으로 채워 키를 맞춘다" 대신 이 방식을 쓴 이유: last_ok_at처럼
    outcome이 아닐 때 "건드리지 않아야"(None으로 덮어쓰면 안 됨) 하는 컬럼이 섞여
    있어, 같은 요청에 넣으려면 어차피 현재값을 다시 읽어와 채워야 해 더 복잡해진다."""
    if not outcomes:
        return {"updated": 0, "deactivated": []}
    current = load_rss_with_health()
    by_id = {s["id"]: s for s in current}
    now_iso = datetime.now(timezone.utc).isoformat()
    headers = {**_headers(), "Prefer": "resolution=merge-duplicates,return=minimal"}

    def base(sid):
        # ⚠️ PostgREST의 POST+on_conflict UPSERT는 내부적으로 "INSERT 시도 후 충돌
        # 시 UPDATE"라, id만 보내면 name/category/subcategory/url(NOT NULL)이 비어
        # INSERT 단계에서 거절된다(23502, 2026-09-22 실전 시험 — 1213건 전부 실패).
        # 실제로는 항상 기존 행이라 값이 바뀔 일 없지만, 방금 읽어온 현재값을 그대로
        # 함께 실어 INSERT 쪽 제약을 만족시킨다(진짜 UPDATE는 결과적으로 동일).
        s = by_id.get(sid, {})
        return {"name": s.get("name", ""), "category": s.get("category", ""),
                "subcategory": s.get("subcategory", ""), "url": s.get("url", "")}

    # total_ok/total_fail(누적치)은 "현재값+1"이 필요해 REST 배치 UPSERT로 한 번에
    # 못 한다(PostgREST는 증분식 UPSERT 미지원) — 소스당 개별 PATCH를 부르면
    # queue_insert 초기 버전과 같은 병목이 재발하므로 아예 갱신 안 함. 지금
    # 판단에 필요한 건 누적치가 아니라 "연속 실패 중인지"뿐이라 없어도 무해하다.
    ok_rows = [{"id": sid, **base(sid), "last_checked_at": now_iso, "consecutive_fails": 0, "last_ok_at": now_iso}
               for sid, o in outcomes.items() if o == "ok"]
    too_old_rows = [{"id": sid, **base(sid), "last_checked_at": now_iso, "consecutive_fails": 0}
                     for sid, o in outcomes.items() if o == "too_old"]

    deactivated = []
    fail_rows, deact_rows = [], []
    for sid, o in outcomes.items():
        if o != "fail":
            continue
        new_fails = (by_id.get(sid, {}).get("consecutive_fails") or 0) + 1
        if new_fails >= fail_threshold and not is_protected_source(by_id.get(sid, {})):
            deact_rows.append({"id": sid, **base(sid), "last_checked_at": now_iso, "consecutive_fails": new_fails,
                                "is_active": False, "deactivated_reason": f"{new_fails}회 연속 실패(자동)"})
            deactivated.append(sid)
        else:
            fail_rows.append({"id": sid, **base(sid), "last_checked_at": now_iso, "consecutive_fails": new_fails})

    updated = sum(_bulk_upsert_sources(rows, headers) for rows in (ok_rows, too_old_rows, fail_rows, deact_rows))
    return {"updated": updated, "deactivated": deactivated}


# ── RSS 수집/처리 분리 큐 (2026-09-22) ──────────────────────────────
# rss_collector.py가 채우고 rss_processor.py가 비운다. articles 테이블과 완전히
# 별개라 다른 writer의 소비 로직에 영향이 없다(newsfinal_db_backup_architecture와
# 같은 원칙: 새 테이블은 GRANT도 RLS와 별도로 확인 — 이미 반영됨, apply_migration
# rss_raw_queue_grants 참고).

# 한 번 쓴 Pixabay 사진은 4일간 다른 기사에 다시 쓰지 않는다(2026-10-27 사용자 지시 — "특정 사진을 쓰면
# 최소한 그 사진은 3~4일은 쓰지 말도록"). 이전엔 24시간(시세 템플릿 20시간)이었고, 다이제스트·날씨 경로엔
# 확인 자체가 없었다.
# 실사고(2026-09-22): 러시아 총선 기사와 베를린 지방선거 기사가 서로 다른 검색어로 Pixabay를 검색했는데도
# 같은 스톡사진(같은 photo id)이 1등으로 나와 무관한 두 기사에 2시간 간격으로 실렸다. 위키미디어 entity
# 경로(백악관 기사에 백악관 사진처럼 "같은 대상은 같은 사진이 맞는" 경우)는 의도된 재사용이라 대상 아님.
PIXABAY_REUSE_HOURS = 96
# 매일 나오는 정기 기사(유가·금값·마켓·날씨 등)는 주제가 같아 후보 사진이 한정적이다 — 4일을 지키려다 검색 결과
# 뒤쪽의 무관한 사진(금값 기사에 성당)까지 내려갔다. 2026-11-18 사용자 지시: "매일 나오는 기사의 경우 타임라인을 2일로".
DAILY_PIXABAY_REUSE_HOURS = 48
# R2 파일 이름 속 Pixabay 사진 id — "article_pixabay_{id}"(일반 기사) 또는 "…_pid{id}"(그 외 전부).
_PIXABAY_ID_RE = re.compile(r"(?:pixabay_|_pid)(\d+)(?!\d)")


def pixabay_ids_used_recently(ids, hours: int = PIXABAY_REUSE_HOURS) -> set:
    """후보 Pixabay 사진 id 중 최근 hours 시간 안에 기사 image_url에 쓰인 것(문자열 id 집합).
    후보 전체를 한 번의 조회로 확인한다. 조회 실패는 예외로 올려 호출자가 판단하게 한다."""
    ids = {str(i) for i in ids if i}
    if not ids:
        return set()
    since = (now_kst() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
    ors = ",".join(f'image_url.ilike."*pixabay_{i}*",image_url.ilike."*pid{i}*"' for i in sorted(ids))
    res = requests.get(
        _url("articles"), headers=_headers(),
        params={"select": "image_url", "created_at": f"gte.{since}", "or": f"({ors})", "limit": "500"},
        timeout=15,
    )
    if res.status_code not in (200, 206):
        raise RuntimeError(f"최근 사용 사진 조회 실패 {res.status_code}: {res.text[:100]}")
    # ilike는 접두 일치도 걸리므로(pid12 ⊂ pid123) 정확한 id만 다시 뽑는다.
    return {m for r in res.json() for m in _PIXABAY_ID_RE.findall(r.get("image_url") or "")} & ids


def hydrate_full_text(rows: list, check_db: bool = True, workers: int = 8) -> int:
    """기사 재료로 쓰기 직전의 원자재 행에 원문 본문(full_text)을 채운다(제자리 수정).

    2026-09-23부터 RSS 처리기는 본문을 저장하지 않는다 — 하루 2만 건 넘는 원자재
    본문이 무료 DB(500MB)를 넘기고 건당 크롤링이 처리량의 병목이었다. 실제로
    기사화되는 소수 행만 여기서 DB 저장분 → 없으면 크롤링 순으로 채우고, 크롤링
    결과는 다시 저장해 다음 사이클이 재사용한다(보존 기간 뒤 cleanup_stale_raw가
    비움). 크롤링 실패는 ""로 저장해 같은 링크를 매 사이클 다시 긁지 않는다.
    2026-09-24: 대상 테이블이 raw_candidates로 바뀌었다(원자재 전용 분리) —
    Aiven 미러는 하지 않는다(원자재는 애초에 미러링 대상이 아님). 채운 건수 반환."""
    todo = [r for r in rows if isinstance(r, dict) and r.get("id") and r.get("full_text") is None]
    if not todo:
        return 0

    if check_db:
        ids = ",".join(str(r["id"]) for r in todo)
        try:
            res = requests.get(_raw_url(), headers=_headers(), timeout=15,
                               params={"select": "id,full_text", "id": f"in.({ids})", "full_text": "not.is.null"})
            stored = {x["id"]: x["full_text"] for x in res.json()} if res.status_code in (200, 206) else {}
        except Exception as e:
            print(f"  ⚠️ 저장된 본문 조회 실패(크롤링으로 진행): {e}")
            stored = {}
        for r in todo:
            if r["id"] in stored:
                r["full_text"] = stored[r["id"]]
        todo = [r for r in todo if r.get("full_text") is None]

    todo = [r for r in todo if str(r.get("url") or "").startswith("http")]
    if not todo:
        return 0

    from concurrent.futures import ThreadPoolExecutor
    from text_crawl import crawl_full_text

    def _crawl(r):
        try:
            return crawl_full_text(r["url"], timeout=8) or ""
        except Exception:
            return ""

    with ThreadPoolExecutor(max_workers=workers) as ex:
        texts = list(ex.map(_crawl, todo))

    filled = 0
    for r, text in zip(todo, texts):
        r["full_text"] = text
        filled += bool(text)
        try:
            requests.patch(f"{_raw_url()}?id=eq.{r['id']}", headers=_headers(), json={"full_text": text}, timeout=15)
        except Exception:
            pass
    print(f"  [본문 보강] {len(todo)}건 크롤링 → {filled}건 확보")
    return filled


def queue_link_exists(link: str) -> bool:
    res = requests.get(
        _url("rss_raw_queue"), headers=_headers(),
        params={"select": "id", "link": f"eq.{link}", "limit": "1"}, timeout=10,
    )
    return res.status_code in (200, 206) and len(res.json()) > 0


def queue_insert(link, title, source_name, category, subcategory,
                  summary_en="", source_published_at=None, raw_tags=None) -> int:
    payload = {
        "link": link, "title": title, "source_name": source_name,
        "category": category, "subcategory": subcategory, "summary_en": summary_en or "",
    }
    if source_published_at:
        payload["source_published_at"] = source_published_at
    if raw_tags:
        payload["raw_tags"] = raw_tags
    headers = {**_headers(), "Prefer": "resolution=ignore-duplicates,return=representation"}
    res = requests.post(_url("rss_raw_queue") + "?select=id", headers=headers, json=payload, timeout=15)
    if res.status_code in (200, 201):
        data = res.json()
        return data[0]["id"] if data else -1
    return -1


def _pg_text(s):
    """Postgres text 컬럼이 거부하는 임베디드 NUL(\\x00)·기타 C0 제어문자를 제거.
    2026-09-22 실전 시험에서 발견: 배치(80건) 안에 한 건이라도 이게 섞이면 그 배치
    전체가 INSERT 자체에서 실패한다(단일 문장이라 부분성공이 안 됨) — buffered
    4631건 중 실제 삽입 160건에 그쳤던 사고의 원인. 일부 RSS(특히 인코딩이 불안정한
    소규모 현지 매체)가 제목·요약에 NUL을 흘려보낸다."""
    if not s:
        return s
    return "".join(c for c in s if c == "\n" or c == "\t" or ord(c) >= 0x20)


def queue_insert_bulk(rows: list) -> int:
    """rss_raw_queue에 여러 행을 한 번의 POST로 적재. 2026-09-22 실전 시험에서 건마다
    개별 POST(queue_insert)를 부르면 소스 1200+개 × 최대 5건에서 순차 왕복이 쌓여
    15분+에도 안 끝났다(존재-확인 병목을 없앤 뒤에도 남아있던 두 번째 병목). rows는
    각각 queue_insert()와 같은 키(link/title/source_name/category/subcategory/
    summary_en/source_published_at/raw_tags)의 dict. 반환값은 실제 삽입된 건수
    (link 충돌로 조용히 스킵된 건 제외).

    ⚠️ 배치 전체가 한 SQL 문이라 이 함수 자체의 정제만으로는 못 막는 오류(그 외
    제약 위반 등)가 또 나올 수 있다 — 실패 시 배치를 반으로 쪼개 재시도하고,
    그래도 안 되면(단일 행까지 쪼개도 실패) 그 행만 버리고 계속 진행해
    한 건이 전체를 막지 않게 한다."""
    if not rows:
        return 0

    def build(rs):
        # ⚠️ PostgREST 배치 INSERT는 배열 안 모든 객체가 "완전히 같은 키 집합"이어야
        # 한다(PGRST102 "All object keys must match") — 값이 없다고 키 자체를 생략하면
        # 배치마다 키 구성이 달라져 요청 전체가 거부된다(2026-09-22 실전 시험: 이분
        # 재시도가 거의 매번 1건까지 쪼개져 15분+ 걸린 진짜 원인. NUL 문자는 원인이
        # 아니었음). 값이 없으면 None으로 채워 키는 항상 동일하게 유지한다.
        return [{
            "link": r["link"], "title": _pg_text(r["title"]), "source_name": r["source_name"],
            "category": r.get("category"), "subcategory": r.get("subcategory"),
            "summary_en": _pg_text(r.get("summary_en")) or "",
            "source_published_at": r.get("source_published_at"),
            "raw_tags": r.get("raw_tags"),
        } for r in rs]

    def post(rs):
        # ⚠️ 2026-09-23 실전 로그로 발견: resolution=ignore-duplicates만으로는 PK(id)
        # 기준 ON CONFLICT를 잡아서, link UNIQUE 제약(rss_raw_queue_link_key, PK가
        # 아님) 충돌은 여전히 그대로 23505/409로 터졌다 — on_conflict=link로 대상
        # 제약을 명시해야 실제로 무시된다. 이게 안 걸려 있던 탓에 큐 백로그가 쌓일
        # 수록(재수집될 때마다 중복 폭증) 아래 이분 재시도가 매 배치 수십 번씩
        # 터져, 이 함수 docstring이 "해결됐다"고 적어둔 15분+ 병목이 실제로는
        # 계속 재발하고 있었다.
        headers = {**_headers(), "Prefer": "resolution=ignore-duplicates,return=representation"}
        try:
            res = requests.post(_url("rss_raw_queue") + "?on_conflict=link&select=id", headers=headers, json=build(rs), timeout=30)
        except requests.RequestException as e:
            print(f"  [WARN] queue_insert_bulk 네트워크 오류({len(rs)}건): {e}")
            return None
        if res.status_code in (200, 201):
            return len(res.json())
        print(f"  [WARN] queue_insert_bulk 실패 status={res.status_code} 건수={len(rs)} body={res.text[:300]}")
        return None

    n = post(rows)
    if n is not None:
        return n
    if len(rows) == 1:
        print(f"  [DROP] 단건도 실패해 포기: {rows[0].get('link')}")
        return 0
    # 절반으로 쪼개 재시도 — 배치 안의 문제 행 하나가 전체를 막지 않게 이분 탐색
    mid = len(rows) // 2
    return queue_insert_bulk(rows[:mid]) + queue_insert_bulk(rows[mid:])


def queue_claim_batch(limit: int = 150) -> list:
    """처리 대기 중(processed=false)인 항목을 오래된 순으로 가져온다.

    ⚠️ 여러 처리기 실행이 동시에 돌면 같은 행을 중복으로 집어갈 수 있다 — 하지만
    run.yml이 concurrency 그룹(cancel-in-progress: false)으로 겹침 자체를 막고 있어
    (newsfinal-auto-run) 지금 구조에서는 발생하지 않는다. 나중에 별도 워크플로에서
    이 큐를 처리하게 되면 SELECT ... FOR UPDATE SKIP LOCKED 같은 잠금이 필요해진다.

    ⚠️ 2026-09-22 실사고: order를 fetched_at.asc 하나로만 뒀더니, 큐 적체를
    조사하다 특정 행들이 attempts=0인 채로 8시간 넘게 전혀 안 뽑히는 걸 발견했다.
    원인은 rss_collector.py의 벌크 INSERT(queue_insert_bulk)가 한 번의 SQL
    문장 안에서 처리되는 행들의 fetched_at 기본값(now())을 문장당 한 번만
    평가해, 같은 배치의 행 수십~수백 건이 마이크로초까지 완전히 같은 값을
    가진다(실측: 78건이 동일 타임스탬프). 2차 정렬 키가 없으면 동석
    타임스탬프 안에서의 순서를 Postgres/PostgREST가 보장하지 않아, 같은
    쿼리를 다시 실행해도 그 그룹 안 어떤 행이 뽑히고 어떤 행이 빠지는지가
    매번 달라질 수 있다 — 그 결과 일부 행이 영원히 못 뽑히는 "고아" 상태가
    됐다. id.asc를 2차 키로 추가해 결정적 순서를 보장한다.

    ⚠️ 2026-09-23: limit을 1000 넘게 줘도 PostgREST 서버 기본 행 상한(추정
    db-max-rows=1000)에 걸려 실제로는 항상 1000건까지만 돌아왔다 —
    run.yml의 MAX_PROCESS_PER_RUN을 1500→1000으로 낮춰 임시 봉합했었는데
    (병렬화 전 실측 처리량 15분/200건 기준으로는 그걸로 충분해 보였다),
    병렬화 이후에도 큐가 계속 순증가(사용자 확인: 시간당 유입 1,000~1,900건
    vs 처리 상한 1,000건/30분)해 진짜 원인(1000행 캡)을 마저 고친다.
    load_rss_with_health()와 같은 방식으로 1000건씩 여러 페이지 돌려
    limit 전체를 채운다."""
    rows, offset, page = [], 0, 1000
    while len(rows) < limit:
        res = requests.get(
            _url("rss_raw_queue"), headers=_headers(),
            params={"select": "*", "processed": "eq.false", "order": "fetched_at.asc,id.asc",
                    "limit": str(min(page, limit - len(rows))), "offset": str(offset)},
            timeout=20,
        )
        if res.status_code not in (200, 206):
            break
        batch = res.json()
        rows.extend(batch)
        if len(batch) < page:
            break
        offset += page
    return rows


def queue_delete(row_id: int):
    res = requests.delete(f'{_url("rss_raw_queue")}?id=eq.{row_id}', headers=_headers(), timeout=10)
    if res.status_code not in (200, 204):
        print(f"[db] queue_delete id={row_id} HTTP {res.status_code}: {res.text[:120]}")


def queue_mark_failed(row_id: int, error: str, max_attempts: int = 3):
    """실패 시 attempts를 늘리고, 상한을 넘으면 영구 실패로 보고 큐에서 지운다
    (깨진 링크 하나가 매 실행 재시도되며 배치를 계속 잡아먹는 걸 방지)."""
    res = requests.get(_url("rss_raw_queue"), headers=_headers(),
                        params={"select": "attempts", "id": f"eq.{row_id}"}, timeout=10)
    attempts = (res.json()[0]["attempts"] + 1) if res.status_code in (200, 206) and res.json() else 1
    if attempts >= max_attempts:
        queue_delete(row_id)
        return
    requests.patch(f'{_url("rss_raw_queue")}?id=eq.{row_id}', headers=_headers(),
                    json={"attempts": attempts, "last_error": str(error)[:500]}, timeout=10)


if __name__ == "__main__":
    init_db()
