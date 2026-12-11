"""
scripts/multilang_translate.py
-------------------------
다국어(글로벌) 채널용 배치 번역기. `domestic_kr_fetcher.py`가 모은 국내
기사(및 한국 관련 데이터저널리즘 기사)를 언어별로 번역해
`article_translations`에 저장한다.

2026-09-08 도입 — 다국어 채널 콘텐츠 전략 최종안: 프론티어/글로벌
기사가 아니라 **국내(한국) 뉴스 번역이 채널의 메인 소스**(사용자 지시:
"해외쪽에는 오히려 한국기사만 번역해서 보여주는게 더 나을 것 같은데").

독립 실행 스크립트다(gdelt_fetcher.py 등과 동일 패턴 — rss_fetcher.py는
import 시점에 파이프라인 전체가 실행되는 구조라 재사용 불가).

번역은 translate_guard.py의 translate_article()(Gemini)로 생성하고,
verify_translation()(NVIDIA, 계열이 다른 모델)로 숫자·사실 보존 여부를
검증한다 — 사용자 지시: "번역도 제미나이 번역이 우수하다지만, 다른
방법도 생각해둬. 최소한 두세번 검증은 필요할테니까", "거의 놀고 있는
엔비디아를 이용해도 괜찮을 것 같고". 검증 실패 시 1회 재시도 후 포기
(해당 언어만 스킵, 다른 언어/기사는 계속 진행).
"""

import os
import time
from datetime import datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

KST = timezone(timedelta(hours=9))

from translate_guard import translate_article, verify_translation, LANG_NAMES
from gemini_client import GeminiClient

try:
    from nvidia_client import call_nvidia
except Exception:
    call_nvidia = None

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
GEMINI_API_KEYS = [
    os.getenv(k) for k in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3",
                            "GEMINI_API_KEY_4", "GEMINI_API_KEY_5", "GEMINI_API_KEY_6", "GEMINI_API_KEY_7")
    if os.getenv(k)
]

LANGUAGES = ["en", "hi", "fr", "es"]  # Phase 2 확장 시 이 리스트만 수정

# 사이클당 처리 기사 수 상한(사용자 지시: "전체 기사를 다 번역할 필요는 없고") —
# 2026-09-09: 애초 10건(언어 4개=40콜) 그대로 유지 — 타임아웃 사고 당시
# 실제 로그(사용자 확인)에 이 스텝은 안 걸려 있었다(걸린 건 GDELT/국내뉴스
# 수집 쪽의 crawl_full_text() 비용). 오히려 너무 낮추면(5건) 국내뉴스
# 수집 백로그(현재 66건) 소진이 느려진다는 지적(사용자: "번역하고 그러면
# 시간이 꽤 걸릴 것 같은데") — Gemini+NVIDIA 호출만이라 크롤링보다 훨씬
# 가볍다(40콜 ≈ 3~5분, 8분 하한선 안에 여유). 별도 커서 없이 매번
# "최신순 미번역분"을 다시 조회하므로 유실 없이 계속 이어진다.
MAX_ARTICLES_PER_CYCLE = 10

# 2026-09-10: 품질 문제 반복(힌디어 한글 유출 재발, 영/불/서 문단 미정리)으로
# 다국어 채널 공개를 내리고 내부 검증 단계로 전환(사용자 지시: "내부
# 어드민에서 해외 기사를 하루에 두세건씩만 올리도록 해서 테스트하자").
# 사이클당 상한(MAX_ARTICLES_PER_CYCLE)과 별개로 "하루(KST)에 신규로 착수하는
# 기사 수" 자체를 낮게 캡핑한다 — 이미 오늘 일부 언어가 저장된 기사는 상한과
# 무관하게 남은 언어를 마저 채운다(신규 착수만 카운트).
DAILY_NEW_ARTICLE_CAP = 3


def _kst_today_start_utc_iso() -> str:
    start_kst = datetime.now(timezone.utc).astimezone(KST).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return start_kst.astimezone(timezone.utc).isoformat()


def _articles_touched_today() -> set:
    """오늘(KST) 이미 하나 이상의 언어가 저장된 article_id 집합."""
    res = requests.get(
        _sb_url("article_translations"),
        headers=_sb_headers(),
        params={"select": "article_id", "created_at": f"gte.{_kst_today_start_utc_iso()}"},
        timeout=15,
    )
    if res.status_code not in (200, 206):
        return set()
    return {row["article_id"] for row in (res.json() or [])}

_gemini_client = GeminiClient(GEMINI_API_KEYS) if GEMINI_API_KEYS else None


def _call_gemini(prompt: str, max_tokens: int = 3500):
    if not _gemini_client:
        return None
    return _gemini_client.call(prompt, max_tokens=max_tokens, start_tier=4, temperature=0.3, timeout=(10, 45))


def _sb_headers():
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }


def _sb_url(table: str) -> str:
    return f"{SUPABASE_URL}/rest/v1/{table}"


def fetch_candidates(limit: int = MAX_ARTICLES_PER_CYCLE) -> list:
    """번역 대상 후보 조회: 국내기사 다중소스 종합 집필본(DomesticKR-Synth,
    domestic_kr_writer.py가 생성 — 2026-09-15부터. 원문 그대로가 아니라
    여러 매체를 클러스터링해 뉴스파이널이 직접 쓴 기사만 번역 대상으로
    삼는다) + 한국 관련 데이터저널리즘(오피넷 국내유가) 기사 중, 아직
    article_translations에 언어 4개가 다 안 채워진 것들. 최신순으로 limit건."""
    res = requests.get(
        _sb_url("articles"),
        headers=_sb_headers(),
        params={
            "select": "id,title_ko,summary_ko,source,subcategory",
            "or": "(source.eq.DomesticKR-Synth,subcategory.eq.국내유가)",
            "order": "created_at.desc",
            "limit": "200",  # 넉넉히 가져와서 아래서 미번역분만 추림(limit건)
        },
        timeout=15,
    )
    if res.status_code not in (200, 206):
        print(f"[후보 조회 실패] {res.status_code} — {res.text[:200]}")
        return []
    articles = res.json() or []

    candidates = []
    for art in articles:
        if len(candidates) >= limit:
            break
        if not art.get("summary_ko") or not art.get("title_ko"):
            continue
        existing = _existing_langs(art["id"])
        missing = [l for l in LANGUAGES if l not in existing]
        if missing:
            candidates.append({**art, "missing_langs": missing})
    return candidates


def _existing_langs(article_id: int) -> set:
    res = requests.get(
        _sb_url("article_translations"),
        headers=_sb_headers(),
        params={"select": "lang", "article_id": f"eq.{article_id}"},
        timeout=10,
    )
    if res.status_code not in (200, 206):
        return set()
    return {row["lang"] for row in (res.json() or [])}


def save_translation(article_id: int, lang: str, title: str, summary: str) -> bool:
    res = requests.post(
        _sb_url("article_translations"),
        headers={**_sb_headers(), "Prefer": "resolution=merge-duplicates,return=representation"},
        json={"article_id": article_id, "lang": lang, "title": title, "summary": summary},
        timeout=15,
    )
    return res.status_code in (200, 201)


def run():
    if not _gemini_client:
        print("[SKIP] GEMINI_API_KEY 없음")
        return
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        print("[SKIP] SUPABASE 환경변수 없음")
        return

    candidates = fetch_candidates()
    touched_today = _articles_touched_today()
    new_budget = max(DAILY_NEW_ARTICLE_CAP - len(touched_today), 0)
    allowed = []
    for c in candidates:
        if c["id"] in touched_today:
            allowed.append(c)  # 오늘 이미 착수한 기사 — 상한과 무관하게 남은 언어 마저 진행
        elif new_budget > 0:
            allowed.append(c)
            new_budget -= 1
    candidates = allowed
    print(f"[multilang_translate] 후보 {len(candidates)}건 "
          f"(오늘 착수 {len(touched_today)}/{DAILY_NEW_ARTICLE_CAP}건)")

    saved = 0
    for art in candidates:
        title_ko, summary_ko = art["title_ko"], art["summary_ko"]
        for lang in art["missing_langs"]:
            title_out, body_out = translate_article(title_ko, summary_ko, _call_gemini, lang=lang)
            if not title_out or not body_out:
                print(f"  ⚠️ [{lang}] 번역 실패 — id={art['id']}")
                continue

            reason = verify_translation(title_ko, summary_ko, title_out, body_out, lang, call_nvidia)
            if reason:
                # 1회 재시도
                title_out, body_out = translate_article(title_ko, summary_ko, _call_gemini, lang=lang)
                reason = verify_translation(title_ko, summary_ko, title_out, body_out, lang, call_nvidia) if title_out else reason
                if reason:
                    print(f"  ⛔ [{lang}] 검증 실패(재시도 후 포기): {reason} — id={art['id']}")
                    continue

            if save_translation(art["id"], lang, title_out, body_out):
                saved += 1
                print(f"  ✓ [{lang}] {LANG_NAMES.get(lang, lang)} 저장 — id={art['id']}")
            time.sleep(1.0)

    print(f"\n✅ multilang_translate 완료 — {saved}건 저장")


if __name__ == "__main__":
    run()
