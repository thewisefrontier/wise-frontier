"""
scripts/cleanup_stale_raw.py
-------------------------------
원자재(클러스터링 후보, raw_candidates 테이블) 정기 삭제(2026-09-04 신설 —
사용자 지적: "이건 리스크인데" → DB 용량 실측 결과 전체 105,697행 중 91%
(96,554건)가 미발행 원자재였고, 그중 70%(74,259건)가 7일 넘은 완전히 죽은
데이터였음. 삭제 로직이 이 저장소에 아예 없었다).

gemini_writer.py의 get_today_articles()는 최근 96시간(4일)치 원자재만
클러스터링 후보로 본다 — 그보다 오래된 원자재는 앞으로도 영원히 다시
쓰이지 않는다. 보존 기준을 정확히 그 96시간으로 맞춘다(여유를 더 두지
않음).

⚠️ 2026-09-24: 원자재를 발행 기사와 같은 무거운 articles 스키마(30여 컬럼)에
넣던 걸 raw_candidates(클러스터링에 실제 쓰는 컬럼만 남긴 좁은 테이블)로
분리했다(하루 6만 건 넘는 원자재의 발행 전환율이 약 0.06%였는데도 무거운
스키마의 행당 오버헤드를 그대로 지고 있었음). raw_candidates는 원자재
전용이라 is_published/source 필터가 필요 없다 — 테이블 전체가 대상이다.
7일이던 보존 기준도 실제 클러스터링 창(96시간)에 정확히 맞춰 줄였다
(예전 "+3일 여유"는 유입량이 지금보다 훨씬 적을 때 정한 값).

⚠️ 2026-09-23: 한 번의 DELETE로 수천 행을 지우다 PostgREST statement timeout에
걸려 실패하는데, 오류를 출력만 하고 exit 0이라 워크플로는 매일 "성공"으로 떴다.
→ 작은 배치로 나눠 지우고, 실패하면 exit 1로 드러나게 한다.

⚠️ 2026-10-01: raw_candidates 삭제가 2026-09-30·10-01 이틀 실패했는데(Supabase 전
billing cycle egress 초과로 추정 — 로컬에서 같은 자격증명으로 재실행하니 바로
성공), 코드 버그는 아니었다. 이참에 집계만 하던 미발행(articles) 정리를
cleanup_stale_unpublished_articles()로 실제 삭제까지 구현(적체 4,117건은 하루
상한을 둬 약 한 달에 걸쳐 해소 — UNPUBLISHED_DELETE_DAILY_CAP 옆 주석 참고).

실행: python scripts/cleanup_stale_raw.py
"""

import os
import sys
import time
import requests
from datetime import timedelta
from dotenv import load_dotenv

sys.stdout.reconfigure(encoding='utf-8')
load_dotenv()

from db import now_kst
from db_write_guard import wait_wal_drain

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")

# 2026-12-11 사용자 지시(Aiven 디스크 59%): 보존기간 줄이기. 원자재를 쓰는 가장 긴 창이 72시간(domestic_kr_writer CANDIDATE_WINDOW_HOURS·
# auto_dedup)이라 96→78시간(여유 6시간). 대기열(rss_raw_queue)은 처리 못 한 채 이틀 넘으면 낡은 소식이라 48시간 넘으면 지운다.
RETENTION_HOURS = int(os.getenv("RAW_CANDIDATE_RETENTION_HOURS", "78"))
QUEUE_RETENTION_HOURS = int(os.getenv("RSS_QUEUE_RETENTION_HOURS", "48"))
BATCH = 300

# 사용자 지시(2026-09-28): 미발행 기사는 3일치만 두고 나머지는 삭제. 적체(2026-10-01
# 실측 4,117건)를 하루에 다 지우면 위험하니 "천천히", "한달치 기준"으로 나눠 지운다
# (2026-10-01 사용자 요청). 최근 7일 평균 신규 유입이 하루 약 240건이라, 상한을
# 400건으로 잡으면 유입을 따라잡으면서도 적체가 약 25일(한 달 안)에 해소된다
# (4117 / (400-240) ≈ 26일). Supabase 월간 한도(egress 5GB, DB 0.5GB)엔 이 자체가
# 거의 영향 없다 — id만 조회(SELECT)하고 Prefer: return=minimal로 지워 응답이
# 가벼워, 하루 상한을 더 낮출 필요는 없다. 상한은 "한 번에 큰 트랜잭션을 만들지
# 않는다"는 안전 목적이다.
# 2026-10-27: 400건 상한이 실제 유입(하루 약 500건 — 자체 기사 100여 건 + 원문 보관 행 400여 건)을 못 따라가 3일 넘은
# 미발행이 1만여 건 쌓여 있었다(사용자: "그냥 미발행 기사도 오래 된건 보존하지 말고 지워"). 적체는 그날 일괄 정리했고,
# 상한은 유입의 몇 배로 올린다(한 번에 큰 트랜잭션을 막는 안전 목적은 300건 배치가 맡는다).
UNPUBLISHED_DELETE_DAILY_CAP = int(os.getenv("UNPUBLISHED_DELETE_DAILY_CAP", "3000"))
# 삭제된 자체 기사는 트리거(log_article_revision)가 행 전체를 article_revisions에 남긴다 — 복구용으로 이 기간만 두고 지운다.
REVISION_KEEP_DAYS = int(os.getenv("REVISION_KEEP_DAYS", "14"))
# 수정 이력(op=UPDATE)은 영구히 쌓이던 것을 30일만 둔다(2026-11-08 사용자 지시 — Aiven 1GB 여유 확보). 30일 넘은 수정을
# 되돌릴 일은 없다. 적체(5831건)는 하루 100건씩 약 두 달에 나눠 지운다(사용자: "하루 100건으로 해") — 몰아서 쓰면 WAL로 디스크가 찬다(같은 날 읽기 전용 사고).
UPDATE_REVISION_KEEP_DAYS = int(os.getenv("UPDATE_REVISION_KEEP_DAYS", "30"))
UPDATE_REVISION_DAILY_CAP = int(os.getenv("UPDATE_REVISION_DAILY_CAP", "100"))


def _headers():
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }


def _batched(filters: dict, apply, table: str = "raw_candidates", max_total: int = None,
             batch: int = BATCH, pause: float = 0) -> int:
    """filters에 맞는 행 id를 batch개씩 조회해 apply(id목록)를 반복. max_total을 주면 그
    건수에서 멈춘다(적체를 한 번에 다 지우면 안 되는 대상용). pause초씩 묶음 사이를 쉰다
    (WAL이 Aiven 백업으로 내보내질 틈 — 1GB 디스크). 처리 건수 반환."""
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    done, last = 0, 0
    while max_total is None or done < max_total:
        if done and pause:
            time.sleep(pause)
        wait_wal_drain()   # 묶음마다 WAL 내보내기를 기다린다 — 몰아 쓰면 1GB 디스크가 차 읽기 전용(2026-11-08)
        # id>last로 이어서 조회한다 — 매번 앞에서부터 다시 찾으면 방금 지운(아직
        # vacuum 전) 죽은 행을 반복해서 훑어 점점 느려지다 타임아웃(실측 1.2만 건째).
        limit = batch if max_total is None else min(batch, max_total - done)
        res = requests.get(url, headers=_headers(), timeout=60,
                           params={**filters, "id": f"gt.{last}", "select": "id", "order": "id",
                                   "limit": str(limit)})
        res.raise_for_status()
        ids = [r["id"] for r in res.json()]
        if not ids:
            return done
        r = apply(url, f"in.({','.join(map(str, ids))})")
        r.raise_for_status()
        last = ids[-1]
        done += len(ids)
        if done % 3000 < batch:
            print(f"    … {done}건")
    return done


def cleanup_stale_unpublished_articles():
    """articles 테이블의 오래된 '미발행' 행 삭제(2026-10-01 — 집계만 하던 preview_unpublished_articles를
    대체). 사용자 지시: 미발행은 3일치만 두고 나머지는 삭제. 적체(2026-10-01 실측 4,117건)는 한 번에
    지우지 않고 하루 UNPUBLISHED_DELETE_DAILY_CAP건까지만 지운다(사용자 요청: "천천히", "한달치 기준").
    대상 조건: is_published=false AND source != DomesticKR-Synth(다국어 내부검증용) AND created_at < now-KEEP_DAYS.
    발행 기사(is_published=true)는 어떤 경우에도 대상이 아니다.
    2026-12-25 사용자 지시("한번 올라간 뉴스는 특별한 이유 없이 지우면 안 된다"): 나중에 미발행으로 바뀌었어도
    first_published_at이 있는 행은 지우지 않는다. 그 전에 지워진 사본(article_revisions)도 남긴다."""
    days = int(os.getenv("UNPUBLISHED_KEEP_DAYS", "3"))
    cutoff = (now_kst() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    filters = {"is_published": "eq.false", "first_published_at": "is.null",
               "source": "neq.DomesticKR-Synth", "created_at": f"lt.{cutoff}"}

    deleted = _batched(
        filters,
        lambda url, ids: requests.delete(url, headers=_headers(), params={"id": ids}, timeout=60),
        table="articles",
        max_total=UNPUBLISHED_DELETE_DAILY_CAP,
    )
    print(f"  ✓ 미발행 기사(articles) {days}일 초과 삭제 {deleted}건 (하루 상한 {UNPUBLISHED_DELETE_DAILY_CAP}건)")

    # 삭제 후에도 남은 적체 규모를 기록해, 하루 상한이 유입을 못 따라가면 로그로 드러나게 한다.
    r = requests.get(f"{SUPABASE_URL}/rest/v1/articles", timeout=60,
                     headers={**_headers(), "Prefer": "count=exact", "Range": "0-0"},
                     params={"select": "id", **filters})
    r.raise_for_status()
    remaining = r.headers.get('content-range', '*/?').split('/')[-1]
    print(f"  → 남은 적체(미발행 {days}일 초과): {remaining}건")

    # 삭제 이력(op=DELETE) 중 보관 기간이 지난 것 — 복구 기회는 REVISION_KEEP_DAYS일이면 충분하고, 안 지우면 용량이 그대로다.
    rev_cutoff = (now_kst() - timedelta(days=REVISION_KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S+09:00")
    purged = _batched(
        {"op": "eq.DELETE", "changed_at": f"lt.{rev_cutoff}", "old_values->>first_published_at": "is.null"},
        lambda url, ids: requests.delete(url, headers=_headers(), params={"id": ids}, timeout=60),
        table="article_revisions",
    )
    print(f"  ✓ 삭제 기사 이력(article_revisions) {REVISION_KEEP_DAYS}일 초과 정리 {purged}건")

    upd_cutoff = (now_kst() - timedelta(days=UPDATE_REVISION_KEEP_DAYS)).strftime("%Y-%m-%d %H:%M:%S+09:00")
    purged = _batched(
        {"op": "eq.UPDATE", "changed_at": f"lt.{upd_cutoff}"},
        lambda url, ids: requests.delete(url, headers=_headers(), params={"id": ids}, timeout=60),
        table="article_revisions",
        max_total=UPDATE_REVISION_DAILY_CAP,
        batch=100, pause=10,   # 사용자: "100건씩 해서 지우는 걸로"
    )
    print(f"  ✓ 수정 이력(article_revisions) {UPDATE_REVISION_KEEP_DAYS}일 초과 정리 {purged}건 (하루 상한 {UPDATE_REVISION_DAILY_CAP}건)")


def main():
    print(f"\n[cleanup_stale_raw] 시작: {now_kst().strftime('%Y-%m-%d %H:%M')} KST")

    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        print("  [SKIP] SUPABASE 환경변수 없음")
        return

    cutoff = (now_kst() - timedelta(hours=RETENTION_HOURS)).strftime("%Y-%m-%d %H:%M")
    print(f"  → 삭제: {cutoff} 이전 원자재(raw_candidates)")
    deleted = _batched(
        {"created_at": f"lt.{cutoff}"},
        lambda url, ids: requests.delete(url, headers=_headers(), params={"id": ids}, timeout=60),
    )
    print(f"  ✓ 삭제 {deleted}건")

    from datetime import datetime, timezone
    q_cutoff = (datetime.now(timezone.utc) - timedelta(hours=QUEUE_RETENTION_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"  → 삭제: {q_cutoff} 이전 미처리 RSS 대기열(rss_raw_queue)")
    q_deleted = _batched(
        {"fetched_at": f"lt.{q_cutoff}"},
        lambda url, ids: requests.delete(url, headers=_headers(), params={"id": ids}, timeout=60),
        table="rss_raw_queue",
    )
    print(f"  ✓ 대기열 삭제 {q_deleted}건")

    cleanup_stale_unpublished_articles()

    print(f"[cleanup_stale_raw] 완료: {now_kst().strftime('%Y-%m-%d %H:%M')} KST")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"  [ERROR] {e}")
        sys.exit(1)
