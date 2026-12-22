"""외국어 제목 영어 번역 단계(설계: notes/translation-design-2026-12-22.md). 한도 우선 설계 — 아직 파이프라인에 연결 안 됨.
- 대상: 개념 사전(concept_dict) 태그가 붙은 외국어 제목만(시간당 ~35건), 한 번 호출에 최대 MAX_TITLES건.
- 호출 수 상한은 상태 저장 없이 시간 게이트로 건다: KST 4시간마다 정시 30분 안에서만 실행 -> 하루 6콜 이하.
- 한도 가드: 오늘 lite 모델 키 중 하나라도 KEY_CALL_CAP 이상 썼으면 건너뜀(조회 실패도 건너뜀 — 기존 near_cap은 실패 시 통과라 안 씀)."""
import json, re
from concept_dict import concepts

MAX_TITLES = 150
KEY_CALL_CAP = 450          # 키당 RPD 500의 90%
RUN_HOURS = (1, 5, 9, 13, 17, 21)   # KST 정시. ponytail: 하루 6회 고정, 부족하면 시각 추가
_FOREIGN_WORDS = re.compile(r"\b(de|la|le|les|der|die|das|und|el|los|las|il|che|het|een|des|du|um|uma|não|nicht|para|por|del|di)\b", re.I)


def is_foreign(t: str) -> bool:
    return bool(re.search(r"[^\x00-\x7f]", t or "")) or len(_FOREIGN_WORDS.findall(t or "")) >= 2


def pick_targets(rows: list, limit: int = MAX_TITLES) -> list:
    """rows: {id,title_en,title_tr?}. 외국어 + 개념 태그 + 미번역만, 입력 순서(최신순) 유지."""
    out = [r for r in rows if not r.get("title_tr") and is_foreign(r.get("title_en")) and concepts(r.get("title_en"))]
    return out[:limit]


def time_gate(now_kst) -> bool:
    return now_kst.hour in RUN_HOURS and now_kst.minute < 30


def budget_ok(cur, today_pacific: str) -> bool:
    """psycopg2 커서. 조회 실패·행 없음(=기록 불명)이면 False."""
    try:
        cur.execute("select coalesce(max(success_calls + error_429),0) from gemini_usage_daily "
                    "where date=%s and model in ('gemini-3.5-flash-lite','gemini-3.1-flash-lite')", (today_pacific,))
        return cur.fetchone()[0] < KEY_CALL_CAP
    except Exception:
        return False


def translate_titles(call, targets: list) -> dict:
    """call(prompt)->str|None. 반환 {id: 영어제목}. 응답 id가 요청 밖이거나 비면 그 항목은 버린다. 실패하면 {}."""
    if not targets:
        return {}
    prompt = ("Translate each news headline to English, keeping names and numbers exact. "
              "Return ONLY a JSON object mapping each id to its English headline.\n"
              + json.dumps({str(t["id"]): t["title_en"] for t in targets}, ensure_ascii=False))
    raw = call(prompt)
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return {}
    try:
        d = json.loads(m.group(0))
    except Exception:
        return {}
    ids = {str(t["id"]) for t in targets}
    return {int(k): v.strip() for k, v in d.items() if k in ids and isinstance(v, str) and v.strip()}
