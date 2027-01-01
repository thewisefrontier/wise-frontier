"""
scripts/market_holiday_digest.py
---------------------------------
오늘 휴장하는 나라의 증시를 한 기사로 합쳐 발행한다(2027-01-01 사용자 지시: "이런 건 기사 하나로 다 합칠 수 있잖아 ...
우리나라도 넣고 휴장인 나라들 싹 조사해서 합쳐"). 나라별 휴장 기사(us/jp/eu/frontier_market_holiday_writer.py)를 대체한다.

- 휴장 판정: exchange_calendars(거래소 캘린더) + 한국시간 기준 날짜. 평일(월~금)에 세션이 없으면 휴장.
  중국·싱가포르는 캘린더가 2027년을 아직 못 덮어서 1월 1일만 고정 규칙으로 휴장 처리한다.
- 직전 거래일 지수는 야후 차트 API(frontier_markets_writer.fetch_yahoo_quote) — 실패한 나라는 지수 문장만 뺀다.
- 하루 1건: url internal://market_holiday_digest_<날짜>. 이미 있으면 건너뛴다(기존 휴장 워크플로 4개가 모두 이 스크립트를 부른다).

실행: python scripts/market_holiday_digest.py
"""

import os
import sys
from datetime import date, datetime, timedelta, timezone

import requests
from dotenv import load_dotenv

load_dotenv()

KST = timezone(timedelta(hours=9))

try:
    from script_leak import detect_script_leak
except Exception as e:  # pragma: no cover
    print(f"  ⛔⛔⛔ [안전장치 비활성화] script_leak import 실패({e})")

    def detect_script_leak(title, body):
        return []

from article_store import insert_final_article, sb_headers as _sb_headers, sb_url as _sb_url
from frontier_markets_writer import fetch_yahoo_quote
from style_guard import josa_euro, josa_eul, ensure_paragraphs
import market_calendar as mc

# (거래소 코드, 나라, 국기, region, 야후 지수 심볼, 지수 이름)
# 평일 주말이 다른 나라(사우디·이스라엘)와 캘린더 범위 밖(인도)은 일부러 뺐다.
EXCHANGES = [
    ("XKRX", "한국", "🇰🇷", "asia", "^KS11", "코스피"),
    ("XTKS", "일본", "🇯🇵", "asia", "^N225", "닛케이225"),
    ("XHKG", "홍콩", "🇭🇰", "asia", "^HSI", "항셍지수"),
    ("XTAI", "대만", "🇹🇼", "asia", "^TWII", "가권지수"),
    ("XBKK", "태국", "🇹🇭", "southeast_asia", "^SET.BK", "SET지수"),
    ("XIDX", "인도네시아", "🇮🇩", "southeast_asia", "^JKSE", "종합주가지수"),
    ("XKLS", "말레이시아", "🇲🇾", "southeast_asia", "^KLSE", "KLCI"),
    ("XPHS", "필리핀", "🇵🇭", "southeast_asia", "PSEI.PS", "PSEi"),
    ("XSES", "싱가포르", "🇸🇬", "southeast_asia", "^STI", "STI"),
    ("XSHG", "중국", "🇨🇳", "asia", "", "상하이종합지수"),
    ("XASX", "호주", "🇦🇺", "oceania", "^AXJO", "ASX200"),
    ("XNZE", "뉴질랜드", "🇳🇿", "oceania", "^NZ50", "NZX50"),
    ("XJSE", "남아공", "🇿🇦", "africa", "^J200.JO", "JSE 전체주가지수"),
    ("XIST", "튀르키예", "🇹🇷", "europe", "XU100.IS", "BIST100"),
    ("XETR", "독일", "🇩🇪", "europe", "^GDAXI", "DAX"),
    ("XPAR", "프랑스", "🇫🇷", "europe", "^FCHI", "CAC40"),
    ("XLON", "영국", "🇬🇧", "europe", "^FTSE", "FTSE100"),
    ("XMIL", "이탈리아", "🇮🇹", "europe", "FTSEMIB.MI", "FTSE MIB"),
    ("XMAD", "스페인", "🇪🇸", "europe", "^IBEX", "IBEX35"),
    ("XAMS", "네덜란드", "🇳🇱", "europe", "^AEX", "AEX"),
    ("XSWX", "스위스", "🇨🇭", "europe", "^SSMI", "SMI"),
    ("XBRU", "벨기에", "🇧🇪", "europe", "^BFX", "BEL20"),
    ("XLIS", "포르투갈", "🇵🇹", "europe", "PSI20.LS", "PSI"),
    ("XWBO", "오스트리아", "🇦🇹", "europe", "^ATX", "ATX"),
    ("XSTO", "스웨덴", "🇸🇪", "europe", "^OMX", "OMXS30"),
    ("XCSE", "덴마크", "🇩🇰", "europe", "^OMXC25", "OMXC25"),
    ("XHEL", "핀란드", "🇫🇮", "europe", "^OMXH25", "OMXH25"),
    ("XOSL", "노르웨이", "🇳🇴", "europe", "OBX.OL", "OBX"),
    ("XWAR", "폴란드", "🇵🇱", "europe", "WIG20.WA", "WIG20"),
    ("XNYS", "미국", "🇺🇸", "north_america", "^GSPC", "S&P500"),
    ("XTSE", "캐나다", "🇨🇦", "north_america", "^GSPTSE", "S&P/TSX 종합지수"),
    ("XMEX", "멕시코", "🇲🇽", "latin_america", "^MXX", "IPC"),
    ("BVMF", "브라질", "🇧🇷", "latin_america", "^BVSP", "보베스파"),
]

# 캘린더가 해당 연도를 못 덮는 거래소는 신정(1월 1일)만 고정 휴장으로 본다.
FIXED_NEW_YEAR = {"XSES", "XSHG"}

GROUP_LABEL = {"asia": "아시아", "southeast_asia": "동남아시아", "oceania": "오세아니아", "africa": "아프리카",
               "europe": "유럽", "north_america": "북미", "latin_america": "중남미"}
GROUP_ORDER = ["asia", "southeast_asia", "oceania", "europe", "north_america", "latin_america", "africa"]

# 공휴일 이름 — 신정은 날짜로 판단하고, 그 밖에는 우리가 가진 나라별 표에서 찾는다(없으면 이름 생략).
_NAME_FNS = {
    "미국": mc.holiday_name, "일본": mc.jp_holiday_name, "영국": mc.uk_holiday_name, "독일": mc.de_holiday_name,
    "프랑스": mc.fr_holiday_name, "남아공": mc.za_holiday_name, "인도네시아": mc.id_holiday_name, "말레이시아": mc.my_holiday_name,
}


def now_kst() -> datetime:
    return datetime.now(timezone.utc).astimezone(KST)


def _calendar(code: str):
    import exchange_calendars as xc
    return xc.get_calendar(code)


def closed_today(code: str, d: date) -> bool:
    """평일(월~금)인데 거래소가 쉬면 True."""
    if d.weekday() >= 5:
        return False
    if code in FIXED_NEW_YEAR:
        return (d.month, d.day) == (1, 1)
    import pandas as pd
    try:
        cal = _calendar(code)
        ts = pd.Timestamp(d)
        if ts > cal.last_session or ts < cal.first_session:
            print(f"  ⚠️ {code}: 캘린더 범위 밖({d}) → 건너뜀")
            return False
        return not cal.is_session(ts)
    except Exception as e:
        print(f"  ⚠️ {code}: 캘린더 조회 실패({e}) → 건너뜀")
        return False


def previous_session(code: str, d: date) -> date | None:
    import pandas as pd
    try:
        return _calendar(code).date_to_session(pd.Timestamp(d), direction="previous").date()
    except Exception:
        return None


def holiday_label(country: str, d: date) -> str | None:
    if (d.month, d.day) == (1, 1):
        return "신정"
    fn = _NAME_FNS.get(country)
    name = fn(d) if fn else None
    return name.split("(")[0].strip() if name else None


def index_sentence(country: str, index_name: str, symbol: str, prev: date | None) -> str:
    q = fetch_yahoo_quote(symbol) if symbol else None
    if not q or q.get("pct") is None or not q.get("price"):
        return ""
    verb = "하락" if q["pct"] < 0 else "상승"
    label = index_name if index_name.endswith("지수") else f"{index_name} 지수"
    when = f"{prev.month}월 {prev.day}일 " if prev else ""
    return f"{country}의 직전 거래일인 {when}{label}는 {q['price']:.2f}에 마감해 전장 대비 {abs(q['pct']):.2f}% {verb}했다."


def build(closed: list, d: date) -> tuple[str, str]:
    names = {holiday_label(c["country"], d) for c in closed}
    one_name = next(iter(names)) if len(names) == 1 and None not in names else None
    n = len(closed)
    day = f"{d.day}일"
    if n == 1:
        head = closed[0]["country"]
    else:
        head = "·".join(c["country"] for c in closed[:4]) + (f" 등 {n}개국" if n > 4 else "")
    title = f"{head} 증시, {day} " + (f"'{one_name}'{josa_euro(one_name)} 휴장" if one_name else "휴장")
    reason = f"'{one_name}'{josa_eul(one_name)} 맞아 " if one_name else ""
    if n > 1:
        lead = f"{n}개국 증시가 {day}(현지시간) {reason}하루 동안 휴장한다. 이날 이들 나라의 주식시장 거래는 진행되지 않는다."
    else:
        lead = f"{closed[0]['country']} 증시가 {day}(현지시간) {reason}하루 동안 휴장한다. 이날 주식시장 거래는 진행되지 않는다."
    paras = [lead]
    by_group = {}
    for c in closed:
        by_group.setdefault(c["region"], []).append(c)
    if n > 1:
        paras.append("휴장 증시는 다음과 같다. " + " ".join(f"{GROUP_LABEL[g]}: {'·'.join(c['country'] for c in by_group[g])}." for g in GROUP_ORDER if g in by_group))
    for g in GROUP_ORDER:
        sents = [c["sentence"] for c in by_group.get(g, []) if c["sentence"]]
        for i in range(0, len(sents), 2):
            paras.append(" ".join(sents[i:i + 2]))
    if not one_name and n > 1:
        reasons = [f"{c['country']}은 '{holiday_label(c['country'], d)}'" for c in closed if holiday_label(c["country"], d)]
        if reasons:
            paras.insert(1, "휴장 사유는 " + ", ".join(reasons) + "이다. 나머지 나라는 현지 공휴일이다.")
    body = "\n\n".join(paras)
    return title, ensure_paragraphs(body)


def already_published(d: date) -> bool:
    url = f"internal://market_holiday_digest_{d.isoformat()}"
    res = requests.get(_sb_url(), headers=_sb_headers(), params={"select": "id", "url": f"eq.{url}", "limit": "1"}, timeout=10)
    return res.status_code in (200, 206) and len(res.json()) > 0


def fetch_image(d: date) -> str:
    try:
        from article_image import fetch_seeded_pixabay_image
        return fetch_seeded_pixabay_image(["closed stock exchange", "stock market holiday", "financial district skyline"],
                                          d.toordinal(), f"market_holiday_digest_{d.isoformat()}")
    except Exception:
        return ""


def main():
    today = date.fromisoformat(os.environ.get("DIGEST_DATE")) if os.environ.get("DIGEST_DATE") else now_kst().date()
    print(f"\n[market_holiday_digest] 시작: {now_kst():%Y-%m-%d %H:%M} KST (대상일 {today})")
    dry = "--dry" in sys.argv
    if not dry and (not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_SERVICE_KEY")):
        print("  [SKIP] SUPABASE 환경변수 없음")
        return
    if not dry and already_published(today):
        print("  → 오늘 휴장 통합 기사 이미 존재 → 스킵")
        return
    closed = []
    for code, country, flag, region, symbol, idx in EXCHANGES:
        if not closed_today(code, today):
            continue
        prev = previous_session(code, today) if code not in FIXED_NEW_YEAR else None
        sent = index_sentence(country, idx, symbol, prev)
        closed.append({"code": code, "country": country, "flag": flag, "region": region, "sentence": sent,
                       "exchange_name": "증권거래소"})
        print(f"  휴장: {country} ({code}) {'지수 ' + sent[:30] if sent else '지수 없음'}")
    if not closed:
        print("  → 오늘 휴장하는 증시 없음 → 스킵")
        return
    title, body = build(closed, today)
    if "--dry" in sys.argv:
        print(title + "\n\n" + body)
        return
    if detect_script_leak(title, body):
        print(f"  ⚠️ [문자 혼입 감지] 저장 차단: {title[:60]}")
        return
    now_str = now_kst().strftime("%Y-%m-%d %H:%M")
    countries = [c["country"] for c in closed]
    payload = {
        "title_en": title, "title_ko": title, "summary_en": "", "summary_ko": body,
        "url": f"internal://market_holiday_digest_{today.isoformat()}", "source": "NewsFinal",
        "category": "금융", "subcategory": "증시휴장", "region": "global",
        "country": closed[0]["country"], "country_flag": closed[0]["flag"], "countries": countries,
        "image_url": fetch_image(today), "score": 1, "created_at": now_str, "first_published_at": now_str,
        "update_log": [{"timestamp": now_str, "note": f"증시 휴장 통합 안내 자동 기사({len(closed)}개국)"}],
        "sent_telegram": 0, "is_published": True,
    }
    aid = insert_final_article(payload)
    print(f"  ✓ 기사 삽입 완료 (articles.id={aid})" if aid > 0 else "  [ERROR] 기사 삽입 실패")


if __name__ == "__main__":
    main()
