"""
scripts/article_image.py
-------------------------
기사 이미지 자동 삽입 공용 모듈. 위키미디어 커먼즈(CC/PD 라이선스)를 먼저
찾고, 없으면 Pixabay 일반 스톡사진으로 대체한다.

원래 gemini_writer.py 안에 있던 로직을 다른 writer 스크립트(gemini_summarizer.py,
econ_writer.py 등)도 공용으로 쓰도록 분리했다(2026-09-01, script_leak.py·
gemini_client.py와 같은 이유 — "다른 기사들에도 사진 자동 삽입을 도입해볼까"
라는 사용자 요청).

call_gemini_fn 인자로 각 스크립트 자신의 call_gemini() 래퍼를 주입받는다 —
스크립트마다 GeminiClient 인스턴스·API 키 세트가 다르기 때문(gemini_client.py
참조). 시그니처는 call_gemini_fn(prompt, max_tokens=30, start_tier=4) 형태를
기대한다(모든 writer 스크립트의 call_gemini 래퍼가 이미 이 시그니처).

사용:
    from article_image import fetch_article_image
    image_url, image_credit = fetch_article_image(title, body, entity, call_gemini)
"""

import html
import os
import re

import requests

import db

PIXABAY_API_KEY = os.getenv("PIXABAY_API_KEY", "")

# 위키미디어 커먼즈는 CC/PD 라이선스 파일만 호스팅하지만, 드물게 마이그레이션
# 잔재로 비자유 파일이 섞여 있을 수 있어 License 값과 Restrictions를 이중 확인한다.
_WIKI_LICENSE_ALLOW = {
    "cc0", "pd", "pd-old", "pd-us",
    "cc-by-1.0", "cc-by-2.0", "cc-by-2.5", "cc-by-3.0", "cc-by-4.0",
    "cc-by-sa-1.0", "cc-by-sa-2.0", "cc-by-sa-2.5", "cc-by-sa-3.0", "cc-by-sa-4.0",
}
_HTML_TAG_RE = re.compile(r'<[^>]+>')

# 위키미디어 커먼즈 검색이 가끔 실제 환자의 얼굴이 나온 노골적인 임상
# 사진을 골라오는 문제(2026-09-07, 사용자 재제보 — "이 기사 사진 전에
# 마음에 안든다고 얘기했던건데 또 올라왔네". "trend_콜레라" 기사가 4일
# 연속 업데이트되면서 같은 사진(Adult_cholera_patient.jpg, 실제 환자
# 임상사진)이 매번 다시 선택됐음 — fetch_wikimedia_image는 시드/회전이
# 없어 같은 검색어에 항상 같은 1등 결과를 반환하기 때문). 확실히 알려진
# 파일은 제목으로 직접 차단하고, "patient"가 파일 제목에 들어간 경우는
# 일반 병원·의료진 사진이 아니라 환자 본인을 찍은 사진일 가능성이 높아
# 통째로 배제한다(위생상 보수적으로 접근 — 놓치는 것보다 잘못 쓰는 게
# 더 나쁨).
_WIKI_TITLE_BLOCKLIST = {
    "file:adult cholera patient.jpg",
    # id=301955(2026-10-10): "Anthropic" 검색 결과가 지배구조 플로차트
    # 일색이다(진짜 사진이 커먼즈에 거의 없음). 영어 제목은 위 "corporate
    # structure" 등 단어 필터로 걸러지지만, 같은 그림의 중국어 병음 제목
    # 사본("gongsi jiagou" = 公司架构 = 회사 구조)은 분류도 비어 있어
    # 단어 필터를 못 피해간다 — 알려진 구체적 파일이라 직접 차단.
    "file:anthropic gongsi jiagou.svg",
}
_WIKI_TITLE_AVOID_WORDS = (
    "patient", "autopsy", "cadaver", "corpse",
    # 2026-09-09 실사고(id=145058, 148140): "콜레라" 검색이 실제 사진이
    # 아니라 "Cholera deaths in Great Britain over the long-term, 1832 to
    # 2016" 같은 Our World In Data 통계 차트를 반환 — 주제어(질병명·경제
    # 지표 등)로 검색하면 위키미디어 커먼즈에 사진과 함께 차트·그래프·지도가
    # 섞여 나오는데, 지금까지는 그걸 걸러내는 규칙이 없었다. 기사 히어로
    # 이미지는 "사진"이어야지 통계 도표가 아니므로 파일 제목에 이런 단어가
    # 있으면 제외한다.
    "chart", "graph", "diagram", "infographic", "statistics", "our world in data",
    "owid", "deaths in", "cases in", "map", "distribution of", "timeline of",
    # 2026-11-30(id=333728 에볼라): "2026 DRC ebola outbreak comparison.jpg" 발병 추이 영문 그래프가 히어로로 붙음
    "comparison",
    # 2026-10-25: JPEG로 올라온 그래프·표도 거른다(여론조사·선거 결과·점유율 계열)
    "opinion poll", "polling", "election results", "results of the", "vote share", "seat projection",
    "table of", "ranking of",
    "trend in", "trends in", "by country", "by year", "per capita",
    # 2026-10-10 실사고(id=301955 — "앤스로픽 AI..." 기사에 회사 소개 사진 대신
    # "Anthropic's corporate structure, updated.svg" 지배구조 플로차트가 붙음,
    # 사용자 재제보 "이 기사 사진 뭐지?"): 위 통계차트 차단은 제목에 "chart/
    # diagram" 등이 박혀 있을 때만 걸리는데, 기업 지배구조도는 "corporate
    # structure"처럼 그 단어들이 전혀 없는 제목을 쓴다. 회사명으로 커먼즈를
    # 검색하면 실제 사진이 거의 없어(비상장 비공개 기업일수록 심함) 이런
    # 조직도·플로차트가 1순위로 잡히기 쉽다.
    "corporate structure", "org chart", "organizational chart", "organisational chart",
    "flowchart", "flow chart", "schematic",
    # 2026-11-18 사용자 제보(id=327152 "크림대교 타격" 기사에 우크라이나 기념우표 전지): 사건을 기념한 우표·
    # 화폐·포스터는 사진이 아니다. 분류 "Wars on stamps of Ukraine"에도 걸린다(우표 확대본 "Enl crimea bridge").
    "stamp", "postage", "philately", "banknote", "postcard", "poster", "coat of arms", "logo",
    # 2026-11-21 일주일 점검: 세르지우 모루 기사에 서명 이미지, 루마니아 지진에 USGS 진도 지도, 국민연합 압수수색에
    # 1940년대 신문 지면이 붙었다.
    "signature", "autograph", "shakemap", "newspaper", "clipping", "infographic",
)

# 2026-09-14 실사고(사용자 재제보 — 위 차트를 걸렀더니 그 자리를 1831년
# 콜레라 정치풍자화(해골 유령이 전장을 짓밟는 그림)가 대신함): 파일명만으론
# 역사적 삽화·풍자화·회화를 못 거른다 — 대신 Commons의 Categories 태그에
# 이런 성격이 명시적으로 붙어있으므로(예: "1831 cartoons", "Cholera in art",
# "Personifications of disease") 그걸로 거른다.
_WIKI_CATEGORY_AVOID_WORDS = (
    "cartoon", "caricature", "satire", "engraving", "etching", "lithograph",
    "woodcut", "painting", "drawing", "personification", " in art", "artworks",
)
# art_weekly_writer.py처럼 명화 자체를 소개하는 기사는 "painting"이 배제
# 사유가 아니라 목적 그 자체다 — 이 목록을 그대로 쓰면 진짜 작품 사진은
# 전부 걸러지고 "painting" 분류가 안 붙은 디테일 클로즈업 사진만 통과한다
# (2026-09-26 실사고: 모네 "수련" 기사에 붓터치 클로즈업만 나옴, 확인해보니
# Commons 상위 결과 "Water-Lily Pond and Weeping Willow.JPG" 등 진품 사진은
# 전부 걸러지고 "Detail of..." 클로즈업만 남았음). 풍자·의인화만 걸러도
# 충분하다(둘 다 이 기능이 다루는 명화가 아님).
_WIKI_CATEGORY_AVOID_WORDS_ARTWORK = ("cartoon", "caricature", "satire", "personification")

def _has_avoid_word(text: str, words) -> bool:
    """차단어를 단어 단위로(복수형 s/es 허용) 찾는다. 2026-11-11: 부분 문자열로 찾던 탓에 "graph"가 분류명
    "Photographs by the U.S. Department of State"에 걸려 미 국무부 공식 인물 사진이 전부 탈락했다(id=323060)."""
    return any(re.search(r"(?<![a-z])" + re.escape(w.strip()) + r"(?:s|es)?(?![a-z])", text) for w in words)


# 파일 제목에 있으면 여러 인물이 같이 찍힌 사진(회담·면담·흉내꾼 등) — fetch_wikimedia_image 참고(2026-11-11).
_WIKI_MULTI_PERSON_WORDS = (" and ", " & ", " with ", " meet ", " meets", " meeting", "courtesy call", " talks",
                            "bilateral", "delegation", "impersonat", " visit to ")


def credit_with_subject(credit: str, name: str) -> str:
    """인물 사진 크레딧 맨 앞에 사진 속 인물을 붙인다.
    2026-12-20 #345329: "사진: Mark Neyman (CC BY-SA 3.0, Wikimedia Commons)"처럼 촬영자 이름만 나가 누구 사진인지 알 수 없었다
    → "사진: 가디 아이젠코트 · 촬영 Mark Neyman (CC BY-SA 3.0, Wikimedia Commons)". 표기 의무 없는 사진("이미지 출처: …")은 "사진: 인물 (…)"로."""
    name = (name or "").split("|")[0].strip()
    if not credit or not name:
        return credit or ""
    _, ko = _wiki_person_info(name)
    who = (ko or name).split(" (")[0]
    if credit.startswith("사진: Wikimedia Commons"):
        return f"사진: {who} · " + credit[len("사진: "):]
    if credit.startswith("사진: "):
        return f"사진: {who} · 촬영 " + credit[len("사진: "):]
    return f"사진: {who} · {credit.replace('이미지 출처: ', '')}"


def fetch_wikimedia_image(query: str, allow_artwork: bool = False, file_title: str = ""):
    """위키미디어 커먼즈에서 CC/PD 라이선스 이미지를 검색한다.

    영화 포스터·앨범 커버 등 저작권이 있는 홍보물은 커먼즈 정책상 애초에
    거의 없다(비자유 콘텐츠는 위키백과 개별 문서에서만 "그 문서 안에서만"
    허용되는 fair use이지 재배포 가능한 자유 라이선스가 아니다) — 인물
    사진·공식 행사 사진·랜드마크 등에서 주로 성과가 난다.

    allow_artwork: True면 art_weekly_writer.py처럼 명화 자체가 목적인
    호출부 — "painting"/"drawing"/판화 계열이 배제 사유가 아니다.

    반환: (image_url, image_credit). CC-BY 계열처럼 저작자 표기 의무가
    있는 라이선스만 image_credit을 채우고, 퍼블릭도메인 등 표기 의무가
    없으면 빈 문자열.
    """
    if not query:
        return None, None
    category_avoid_words = _WIKI_CATEGORY_AVOID_WORDS_ARTWORK if allow_artwork else _WIKI_CATEGORY_AVOID_WORDS
    try:
        res = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                # file_title: 검색 대신 특정 파일 하나만 검사(위키백과 문서 대표 사진, wikipedia_lead_file 참고)
                **({"titles": file_title} if file_title else
                   {"generator": "search", "gsrsearch": query, "gsrnamespace": 6, "gsrlimit": 8}),
                "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime",
                # 원본을 그대로 링크하면 히어로 이미지(max-height:420px)에
                # 비해 과도하게 큰 파일(커먼즈 원본은 수 MB인 경우도 흔함)이
                # 그대로 로드된다 — iiurlwidth로 960px 스케일 썸네일 URL을
                # 같이 받아온다(2026-09-04 "최적화는 해둬야지" 사용자 지시,
                # 공식 MediaWiki API 문서로 thumburl 필드 확인 후 반영).
                "iiurlwidth": 960,
                "format": "json",
            },
            headers={"User-Agent": "NewsFinalBot/1.0 (+https://newsfinal.co.kr)"},
            timeout=15,
        )
        if res.status_code != 200:
            return None, None
        # 검색 관련도가 부정확할 때가 있다(실측: "Central African Republic conflict"
        # 검색이 무관한 "Armed conflict zones in Myanmar.png"를 반환) — 쿼리의
        # 핵심 단어(보통 국가·질병명, 장르 접미사 앞부분)가 파일 제목에 실제로
        # 있는지 최소한으로 확인한다.
        _GENRE_SUFFIXES = {"conflict", "war", "violence", "disease", "civil", "coup", "crisis"}
        _q_words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]+", query) if w.lower() not in _GENRE_SUFFIXES]
        anchor = _q_words[0].lower() if _q_words else ""

        pages = ((res.json().get("query") or {}).get("pages")) or {}
        # 2026-11-11 실사고(사용자 제보, id=323060 — 트럼프·카타르 총리 회담 기사에 "Fumio Kishida and
        # Mohammed bin Abdulrahman Al Thani at the Japanese Kantei" 일본 총리 면담 사진): ① pages는 검색 순위가 아니라
        # pageid 순 dict라 관련도 7~8위가 먼저 뽑혔다 — "index"(검색 순위)로 정렬한다. ② 제목이 "A and B"·"A & B"·
        # "meets" 식이면 다른 인물이 같이 찍힌 사진이다 — 검색어 자체에 그 말이 없으면 뺀다. ③ 인물만 잘라낸
        # "(cropped)"·공식 "portrait"를 앞으로 당긴다(같은 검색에 단독 사진이 있었다).
        q_lower = query.lower()
        # 명화 소개(allow_artwork)는 작품 제목에 "and"가 흔하다("Water-Lily Pond and Weeping Willow") — 거르지 않는다.
        # file_title(위키백과 문서 대표 사진)은 편집자가 고른 본인 초상 — 여러 인물·이름 확인을 건너뛴다(대표 사진이
        # "Keir Starmer visits China (cropped)"처럼 다른 행사 사진을 잘라낸 경우가 흔하다)
        multi = [] if (allow_artwork or file_title) else [w for w in _WIKI_MULTI_PERSON_WORDS if w.strip() not in q_lower]
        def _rank(p):
            t = (p.get("title") or "").lower()
            return (0 if ("(cropped)" in t or "portrait" in t) else 1, p.get("index", 99))
        ranked = [p for p in sorted(pages.values(), key=_rank)
                  if not any(w in (p.get("title") or "").lower().replace("_", " ") for w in multi)]
        for page in ranked:
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            # 2026-10-25 사용자 지시("웬만하면 그래프는 넣지 않도록 하자. 직접 만들어서 넣는 게 아니라면
            # 의미가 없어") — id=318735(세르비아 총선)에 "Opinion polling for the 2026 Serbian
            # parliamentary election.svg" 여론조사 추세 그래프가 붙었다. 제목 차단어로 그래프를 하나씩
            # 막는 방식은 매번 새 이름(polling·results…)에 뚫렸다. 커먼즈의 SVG·PNG는 거의 전부
            # 그래프·지도·도표·로고라 형식 자체로 거르고, 사진 형식(JPEG·WebP)만 쓴다.
            if info.get("mime") not in ("image/jpeg", "image/webp"):
                continue
            title_lower = (page.get("title") or "").lower()
            # 2026-09-14 실사고(사용자 재제보, id=171860 등 — 몇 주 전 이미
            # 차단했다고 생각한 "Cholera deaths in Great Britain" OWID 차트가
            # 계속 콜레라 기사에 다시 붙었다): 실제 파일명이
            # "Cholera-deaths-in-great-britain.jpg"처럼 공백 대신 하이픈을
            # 쓰고 있어서, _WIKI_TITLE_AVOID_WORDS의 "deaths in" 같은 공백
            # 포함 문구가 부분일치조차 안 되고 있었다 — 아래에서만 정규화하고
            # 원래 title_lower(anchor 비교 등)는 그대로 둔다.
            title_norm = title_lower.replace("-", " ").replace("_", " ")
            if title_lower in _WIKI_TITLE_BLOCKLIST:
                continue
            if _has_avoid_word(title_norm, _WIKI_TITLE_AVOID_WORDS):
                continue
            # allow_artwork여도 "Detail of ..." 클로즈업 사진은 배제 — 붓터치만
            # 나오고 작품 전체 구도(연꽃·물 등)가 안 보인다(위 실사고).
            if allow_artwork and ("detail of" in title_norm or "(detail)" in title_norm):
                continue
            if anchor and anchor not in title_lower and not file_title:
                continue
            if (info.get("width") or 0) < 300 or (info.get("height") or 0) < 200:
                continue
            meta = info.get("extmetadata") or {}
            # 2026-09-14 추가(사용자 재제보 — 위 차트 문제를 고치자마자 그
            # 자리를 대신한 결과가 1831년 콜레라를 해골 유령으로 그린 정치
            # 풍자화(Robert Seymour 작, Commons 분류: "1831 cartoons",
            # "Cholera in art", "Personifications of disease")였다. 파일명·
            # 제목만으론 이런 역사적 삽화/풍자화를 못 걸렀는데, Commons가
            # 분류(Categories)에 정확히 이런 태그를 달아두므로 그걸로 거른다
            # — 통계 도표(위 title 필터)와 함께 "사진이 아닌 것" 전반을
            # 배제하는 목적.
            categories_lower = (meta.get("Categories", {}).get("value") or "").lower()
            # 2026-10-10(id=301955 같은 건): 제목엔 안 걸리지만 분류에 "Diagram
            # images that should use vector graphics"처럼 명시된 경우도 있어,
            # 제목 차단어(차트·다이어그램 등)를 분류 문자열에도 똑같이 적용한다.
            if _has_avoid_word(categories_lower, _WIKI_TITLE_AVOID_WORDS):
                continue
            if _has_avoid_word(categories_lower, category_avoid_words):
                continue
            # 2026-10-20 실사고(사용자 제보, id=316082 — "프랑스 시위 격화로
            # 체포 2400명 육박" 2026년 기사에 2005년 프랑스 폭동 때 만들어진
            # "체포자 수" 꺾은선 그래프가 붙음): 파일명이 "2005france riots
            # arrests.png"라 제목·분류 차단어("chart"/"graph" 등) 어디에도
            # 안 걸렸다 — 2005년 사건용으로 만든 그래프인데 "riots"·"arrests"
            # 키워드만 겹쳐 2026년 전혀 다른 사건 기사에 잘못 붙은 것. 이
            # 파일의 ImageDescription은 "created by [사용자] for the article
            # [위키백과 문서]"— 위키백과 에디터가 그 문서 전용으로 직접 그린
            # 도표라는 뜻이라, 파일명에 chart/graph가 없어도 사진이 아님을
            # 알 수 있는 일반적인 신호다. 이 패턴이 있으면 제목 필터를
            # 우회하는 모든 수제 도표·지도·그래프에 똑같이 적용된다.
            description_lower = html.unescape(
                _HTML_TAG_RE.sub("", meta.get("ImageDescription", {}).get("value", ""))
            ).lower()
            if "created by" in description_lower and "for the article" in description_lower:
                continue
            license_key = (meta.get("License", {}).get("value") or "").lower()
            # "personality"(초상권 주의)는 광고·상업적 보증 금지 안내라 보도 사진엔 문제없다 — 이걸로 막으면 유명인
            # 사진이 대부분 탈락했다(2026-11-18 실측: 위키백과 대표 사진인 패틴슨·와인스틴·피에르 사진 전부). 상표·휘장 등
            # 다른 제한은 계속 막는다.
            restrictions = {r.strip() for r in (meta.get("Restrictions", {}).get("value") or "").split("|") if r.strip()}
            if (restrictions - {"personality"}) or license_key not in _WIKI_LICENSE_ALLOW:
                continue
            url = info.get("thumburl") or info.get("url", "")
            if not url:
                continue
            attribution_required = (meta.get("AttributionRequired", {}).get("value") or "").lower() == "true"
            if attribution_required:
                artist = html.unescape(_HTML_TAG_RE.sub("", meta.get("Artist", {}).get("value", ""))).strip()[:80]
                license_name = html.unescape(meta.get("LicenseShortName", {}).get("value", ""))
                credit = f"사진: {artist} ({license_name}, Wikimedia Commons)" if artist \
                    else f"사진: Wikimedia Commons ({license_name})"
            else:
                # 표기 의무는 없지만 credit을 빈 문자열로 두면, 위키미디어
                # 이미지도 R2에 재업로드되어 URL만으로는 출처를 구분 못 하는
                # 프론트엔드(docs/js/image-credit.js)가 "Pixabay"로 잘못
                # 추정한다(2026-09-08 발견). 명시적으로 채워서 오추정을 막는다.
                credit = "이미지 출처: Wikimedia Commons"
            return url, credit
    except Exception as e:
        print(f"  ⚠️ 위키미디어 검색 실패: {e}")
    return None, None


# ── 다른 나라 장소가 찍힌 스톡사진 차단 (2026-10-13 실사고 2건) ──────────────
# id=308347(북미 날씨): "united states skyline landmark" 검색 30건 중 절반이 런던·
# 파리·시드니였는데 _is_image_suitable()이 "landmark" 태그만 보고 통과시켜 런던
# 웨스트민스터 궁이 실렸다. id=308571(미 연준): 일반 키워드 검색 1등이 프랑크푸르트
# 유럽중앙은행 건물(태그 "ecb, frankfurt, europe")이었다. Pixabay 태그로 "관련성"은
# 못 믿지만(newsfinal_pixabay_cross_script_dedup), 태그에 지명이 **명시**돼 있으면
# 그 사진이 그 장소일 가능성은 높다 — 기사와 다른 나라 지명이 붙은 사진은 뺀다.
# 키는 Pixabay 태그(소문자, 쉼표로 나뉜 구 전체와 일치해야 함), 값은 한국어 국가명
# (weather_report.COUNTRIES 키·기사 본문 표기와 같은 형태). 새 사례가 나오면 추가.
_PLACE_TAG_COUNTRY = {
    # 국가명·별칭
    "nigeria": "나이지리아", "kenya": "케냐", "south africa": "남아공", "egypt": "이집트",
    "morocco": "모로코", "algeria": "알제리", "ethiopia": "에티오피아", "ghana": "가나",
    "tanzania": "탄자니아", "angola": "앙골라", "vietnam": "베트남", "indonesia": "인도네시아",
    "thailand": "태국", "philippines": "필리핀", "myanmar": "미얀마", "cambodia": "캄보디아",
    "malaysia": "말레이시아", "singapore": "싱가포르", "saudi arabia": "사우디아라비아",
    "united arab emirates": "아랍에미리트", "uae": "아랍에미리트", "turkey": "튀르키예",
    "israel": "이스라엘", "iran": "이란", "iraq": "이라크", "qatar": "카타르", "jordan": "요르단",
    "india": "인도", "bangladesh": "방글라데시", "pakistan": "파키스탄", "sri lanka": "스리랑카",
    "nepal": "네팔", "kazakhstan": "카자흐스탄", "uzbekistan": "우즈베키스탄", "kyrgyzstan": "키르기스스탄",
    "dominican republic": "도미니카공화국",
    "brazil": "브라질", "mexico": "멕시코", "argentina": "아르헨티나", "chile": "칠레",
    "colombia": "콜롬비아", "peru": "페루", "cuba": "쿠바",
    "united states": "미국", "usa": "미국", "america": "미국", "american": "미국", "us": "미국",
    "canada": "캐나다", "canadian": "캐나다", "japan": "일본", "japanese": "일본",
    "china": "중국", "chinese": "중국", "mongolia": "몽골", "south korea": "한국", "korea": "한국",
    "united kingdom": "영국", "uk": "영국", "england": "영국", "britain": "영국", "british": "영국",
    "scotland": "영국", "germany": "독일", "german": "독일", "france": "프랑스", "french": "프랑스",
    "italy": "이탈리아", "italian": "이탈리아", "spain": "스페인", "russia": "러시아",
    "poland": "폴란드", "ukraine": "우크라이나", "australia": "호주", "new zealand": "뉴질랜드",
    "netherlands": "네덜란드", "holland": "네덜란드", "switzerland": "스위스", "austria": "오스트리아",
    "czech republic": "체코", "hungary": "헝가리", "greece": "그리스", "portugal": "포르투갈",
    "europe": "유럽", "european": "유럽", "eu": "유럽", "european union": "유럽",
    # 스톡사진에 자주 나오는 도시·명소 (2026-10-13 실측 검색결과에서 확인된 것 위주)
    "london": "영국", "westminster": "영국", "westminster palace": "영국", "palace of westminster": "영국",
    "big ben": "영국", "tower bridge": "영국", "london eye": "영국", "river thames": "영국", "thames": "영국",
    "paris": "프랑스", "eiffel tower": "프랑스", "seine": "프랑스",
    "frankfurt": "독일", "berlin": "독일", "hamburg": "독일", "munich": "독일",
    "ecb": "유럽", "european central bank": "유럽",
    "new york": "미국", "new york city": "미국", "nyc": "미국", "manhattan": "미국", "brooklyn": "미국",
    "empire state building": "미국", "statue of liberty": "미국", "washington": "미국",
    "chicago": "미국", "los angeles": "미국", "san francisco": "미국", "golden gate bridge": "미국",
    "toronto": "캐나다", "ottawa": "캐나다", "vancouver": "캐나다", "montreal": "캐나다",
    "sydney": "호주", "sydney opera house": "호주", "melbourne": "호주",
    "dubai": "아랍에미리트", "burj khalifa": "아랍에미리트", "abu dhabi": "아랍에미리트",
    "istanbul": "튀르키예", "budapest": "헝가리", "prague": "체코", "vienna": "오스트리아",
    "rome": "이탈리아", "venice": "이탈리아", "florence": "이탈리아", "tuscany": "이탈리아", "milan": "이탈리아",
    "madrid": "스페인", "barcelona": "스페인", "amsterdam": "네덜란드", "moscow": "러시아",
    "tokyo": "일본", "kyoto": "일본", "osaka": "일본", "beijing": "중국", "shanghai": "중국", "hong kong": "중국",
    "seoul": "한국", "bangkok": "태국", "hanoi": "베트남", "ho chi minh": "베트남",
    "rio de janeiro": "브라질", "mumbai": "인도", "delhi": "인도", "cairo": "이집트",
    # 세계 유명 명소 (2026-11-09 id=323929: 아르헨티나 교황 방문 기사에 타지마할 사진 — 태그에 나라명이 없어
    # 통과. 일반 키워드 검색은 'landmark·monument·architecture' 류 명소 사진을 자주 끌어온다)
    "taj mahal": "인도", "agra": "인도", "india gate": "인도", "jaipur": "인도", "varanasi": "인도", "kerala": "인도",
    "great wall": "중국", "great wall of china": "중국", "forbidden city": "중국", "terracotta army": "중국",
    "pyramids": "이집트", "pyramid": "이집트", "giza": "이집트", "sphinx": "이집트", "luxor": "이집트",
    "petra": "요르단", "angkor wat": "캄보디아", "angkor": "캄보디아", "machu picchu": "페루", "cusco": "페루",
    "christ the redeemer": "브라질", "colosseum": "이탈리아", "pisa": "이탈리아", "vatican": "이탈리아",
    "st peter's basilica": "이탈리아", "sagrada familia": "스페인", "alhambra": "스페인", "seville": "스페인",
    "acropolis": "그리스", "parthenon": "그리스", "athens": "그리스", "santorini": "그리스",
    "kremlin": "러시아", "red square": "러시아", "saint basil's cathedral": "러시아", "st petersburg": "러시아",
    "neuschwanstein": "독일", "brandenburg gate": "독일", "louvre": "프랑스", "notre dame": "프랑스",
    "mont saint michel": "프랑스", "buckingham palace": "영국", "stonehenge": "영국", "edinburgh": "영국",
    "white house": "미국", "capitol": "미국", "lincoln memorial": "미국", "mount rushmore": "미국",
    "times square": "미국", "las vegas": "미국", "grand canyon": "미국", "cn tower": "캐나다",
    "petronas towers": "말레이시아", "kuala lumpur": "말레이시아", "marina bay sands": "싱가포르",
    "mount fuji": "일본", "fuji": "일본", "hagia sophia": "튀르키예", "blue mosque": "튀르키예",
    "cappadocia": "튀르키예", "jerusalem": "이스라엘", "tel aviv": "이스라엘", "dead sea": "이스라엘",
    "table mountain": "남아공", "cape town": "남아공", "chichen itza": "멕시코", "mexico city": "멕시코",
    "marrakech": "모로코", "bali": "인도네시아", "jakarta": "인도네시아", "halong bay": "베트남",
    "buenos aires": "아르헨티나", "patagonia": "아르헨티나", "iguazu falls": "아르헨티나", "lima": "페루",
}
_EUROPE_KO = {"영국", "독일", "프랑스", "이탈리아", "스페인", "러시아", "폴란드", "우크라이나",
              "네덜란드", "스위스", "오스트리아", "체코", "헝가리", "그리스", "포르투갈", "유럽"}


def pixabay_tag_countries(hit: dict) -> set:
    """Pixabay 결과 태그에 명시된 지명을 한국어 국가명 집합으로."""
    tags = {t.strip().lower() for t in (hit.get("tags") or "").split(",")}
    return {_PLACE_TAG_COUNTRY[t] for t in tags if t in _PLACE_TAG_COUNTRY}


def allowed_countries_from_text(text: str) -> set:
    """기사 본문에 한국어로 등장하는 나라(=이 나라 지명이 붙은 사진은 괜찮다)."""
    found = {ko for ko in set(_PLACE_TAG_COUNTRY.values()) if ko in (text or "")}
    if found & _EUROPE_KO:
        found.add("유럽")
    return found


def countries_named_in_query(query: str) -> set:
    """검색어에 지명이 들어 있으면("tokyo stock exchange") 그 나라 사진은 정답이다."""
    q = f" {(query or '').lower()} "
    return {ko for place, ko in _PLACE_TAG_COUNTRY.items() if f" {place} " in q}


def filter_foreign_place_hits(hits: list, allowed: set, label: str = "") -> list:
    """허용 국가(+검색어에 나온 나라) 밖의 지명이 태그에 박힌 사진을 뺀다. 지명 없는 일반 사진은 통과."""
    allowed = set(allowed) | countries_named_in_query(label)
    if allowed & _EUROPE_KO:
        allowed.add("유럽")
    kept = [h for h in hits if not (pixabay_tag_countries(h) - allowed)]
    if len(kept) < len(hits):
        print(f"  🖼️ 다른 나라 지명 사진 {len(hits) - len(kept)}/{len(hits)}건 제외{f' ({label})' if label else ''}")
    return kept


def fetch_seeded_pixabay_image(keywords: list, seed: int, key_hint: str, allowed_countries: set = frozenset()) -> str:
    """고정 키워드 풀에서 seed로 결정론적으로 하나를 골라 Pixabay에서 검색하고
    R2에 영구 저장한다. 실패 시 빈 문자열.

    Gemini 호출 없이(=API 비용 없이) 매번 다른, 그러나 재현 가능한 사진을
    쓰고 싶은 데일리 템플릿 기사(유가·환율·글로벌 마켓 동향 등, 주제가
    매일 같아 키워드를 그때그때 새로 뽑을 이유가 없는 경우)용이다.
    fetch_article_image()와 달리 Gemini 호출이 없어 call_gemini_fn 주입이
    필요 없다.

    원래 oil_price_writer.py/opinet_price_writer.py/opinet_weekly_writer.py/
    frontier_markets_writer.py 4곳에 거의 동일한 코드로 복붙돼 있었다
    (2026-09-02 감사로 확인). seed는 보통 date.toordinal() — 키워드 선택과
    같은 날짜 안의 Pixabay 검색결과 중 선택 둘 다에 재사용해 동일 입력에
    항상 같은 사진이 나오게 한다. key_hint는 R2 저장 키 접두사(호출부마다
    달라 그대로 파라미터로 받는다, 예: f"oil_{price_date.isoformat()}").
    """
    if not PIXABAY_API_KEY or not keywords:
        return ""
    # 2026-10-29 실사고(사용자 지적 — 장중특징주 구글·아마존과 다음 날 종목동향 3건이
    # 같은 사진): 재사용 확인 자체는 정상이었지만, "다른 나라 지명" 필터가 10장 중 8장을
    # 걸러 후보가 2장뿐이었고 둘 다 최근 사용이라 고정 인덱스로 후퇴했다. 한 키워드만
    # 보던 것을 → 한 번에 50장씩 받고, 그래도 전부 최근 사용이면 다음 키워드로 넘어간다.
    # 모든 키워드가 소진됐을 때만 첫 키워드의 고정 인덱스로 후퇴(기존 동작).
    fallback = None
    for k in range(len(keywords)):
        query = keywords[(seed + k) % len(keywords)]
        try:
            hits = _pixabay_hits(query, allowed_countries)
        except Exception as e:
            print(f"  ⚠️ Pixabay 실패: {e}")
            return ""
        if not hits:
            print(f"  ⚠️ Pixabay 결과 없음: {query}")
            continue
        # 2026-09-23 실사고(사용자 지적 — "종목동향이랑 글로벌마켓동향의 사진이
        # 같다"): 서로 다른 데일리 템플릿 스크립트가 같은 날 비슷한 금융 키워드로 검색해
        # seed%len(hits) 고정 인덱스가 같은 사진을 가리켰다 — 시작 인덱스는 seed로
        # 정하되 최근 4일 내 쓰인 사진(photo id)은 건너뛴다(결정론 유지).
        start = seed % len(hits)
        fallback = fallback or (query, hits[start])
        try:
            used = db.pixabay_ids_used_recently([h.get("id") for h in hits], hours=db.DAILY_PIXABAY_REUSE_HOURS)
        except Exception as e:
            print(f"  ⚠️ 최근 사용 이미지 확인 실패(그냥 진행): {e}")
            break
        hit = next((h for h in hits[start:] + hits[:start] if str(h.get("id")) not in used), None)
        if hit:
            return _store_pixabay_hit(query, hit, key_hint)
        print(f"  🖼️ 후보 {len(hits)}장 모두 최근 사용 ({query}) → 다음 키워드")
    if not fallback:
        return ""
    return _store_pixabay_hit(fallback[0], fallback[1], key_hint)


def _pixabay_hits(query: str, allowed_countries) -> list:
    res = requests.get(
        "https://pixabay.com/api/",
        params={
            "key": PIXABAY_API_KEY,
            "q": query,
            "image_type": "photo",
            "safesearch": "true",
            "per_page": 50,
        },
        timeout=15,
    )
    if res.status_code != 200:
        raise RuntimeError(f"Pixabay {res.status_code}: {res.text[:100]}")
    hits = filter_foreign_place_hits(res.json().get("hits", []), set(allowed_countries), query)
    return [h for h in hits if tags_match_query(h.get("tags", ""), query) and not is_unfit_stock(h.get("tags", ""))]


_UNFIT_STOCK_TAGS = re.compile(r"\b(toys?|figurines?|figures?|lego|playmobil|miniatures?|dioramas?|dolls?|plush|"
                               r"covid|covid-19|coronavirus|corona)\b")


def is_unfit_stock(tags: str) -> bool:
    """뉴스 사진으로 부적절한 Pixabay 사진. 2026-11-21 일주일 점검(사용자 지시): 사망 사고·범죄 기사에 장난감 경찰
    피규어·레고·디오라마가 5건, 홍역·콜레라 기사에 "COVID-19" 사진이 2건 붙었다."""
    return bool(_UNFIT_STOCK_TAGS.search((tags or "").lower()))


def tags_match_query(tags: str, query: str) -> bool:
    """Pixabay 사진 태그가 검색어 단어를 충분히 담는지(2단어 이상 검색어면 2개, 1단어면 1개).
    2026-11-18 사용자 제보(id=327094 금값 기사에 성당 천장, id=327095 뉴욕증시 기사에 러시아 여권+유로 지폐): 최근
    사용 사진을 피하려 50장 중 뒤쪽 순위로 내려가면 검색어와 거의 무관한 사진이 섞인다 — 성당은 "gold" 태그
    하나로만 "gold bars bullion"에 걸렸다."""
    def stem(w):
        return w[:-1] if len(w) > 3 and w.endswith("s") else w
    tag_words = {stem(w) for w in re.findall(r"[a-z]+", (tags or "").lower())}
    q_words = {stem(w) for w in re.findall(r"[a-z]+", query.lower()) if len(w) >= 3}
    need = min(2, len(q_words))
    return len(q_words & tag_words) >= need


def _store_pixabay_hit(query: str, hit: dict, key_hint: str) -> str:
    try:
        # largeImageURL(최대 1280px)이 아니라 webformatURL(최대 640px)을 쓴다
        # — 기사 히어로 이미지는 CSS상 max-height:420px라 1280px가 과잉이고,
        # R2 저장 용량만 몇 배로 먹는다(2026-09-04 사용자 지적 — "사진이
        # DB에 용량을 제법 차지할텐데, 최대한 아끼는 법을 찾아봐". DB 자체엔
        # URL 문자열만 들어가 영향 없지만 R2 저장 용량은 실제로 아낄 수 있음).
        raw_url = hit.get("webformatURL", "") or hit.get("largeImageURL", "")
        if not raw_url:
            return ""
        from image_store import store_image
        # key_hint에 photo id를 접미사로 남겨야 db.pixabay_ids_used_recently()가 다음번에
        # 매치할 수 있다 — 스크립트별 접두어(oil_/frontier_markets_ 등)는 그대로
        # 유지해 파일명으로 어느 스크립트가 만들었는지 여전히 식별 가능하다.
        url = store_image(raw_url, key_hint=f"{key_hint}_pid{hit.get('id')}")
        print(f"  🖼️ 이미지: {query} → {url[:70]}")
        return url or ""
    except Exception as e:
        print(f"  ⚠️ Pixabay 실패: {e}")
    return ""


# 2026-09-14 추가(사용자 재제보 3연속 — 콜레라 기사 이미지가 "영국 콜레라
# 통계 차트" → (제목 정규화로 고침) "1831년 콜레라 정치풍자화" → (카테고리
# 필터로 고침) "콜레라 독소 분자생물학 도해"로 계속 다른 비사진 콘텐츠가
# 그 자리를 대신했다): 질병명 같은 범용 엔티티는 위키미디어 커먼즈에 사진
# 보다 통계자료·역사삽화·생물학 도해가 압도적으로 많다(질병 자체가 백과
# 문서화 대상이라 그런 자료가 먼저 쌓임) — 파일명/분류로 하나씩 걸러내는
# 건 새 사례가 계속 나오는 한계가 뚜렷하다. 이런 엔티티는 위키미디어를
# 아예 건너뛰고 곧장 아래 Gemini+Pixabay 경로로 간다 — Pixabay는
# image_type=photo로 API 자체에서 실사진만 반환해 이 문제가 구조적으로
# 없고, 검색어도 엔티티 하나가 아니라 기사 제목·본문 기반이라 더 맥락에
# 맞는다.
_WIKIMEDIA_UNRELIABLE_ENTITIES = {"cholera", "mpox", "ebola virus disease"}


# 이 목록에 있는 이름이 Pixabay 태그에 섞여 있으면 후보에서 제외한다.
# 2026-09-22 실사고: "political rally campaign speech crowd"처럼 인명을 뺀
# 지극히 일반적인 검색어에도 트럼프 유세 사진이 1등으로 나옴 — Pixabay가
# 유명 정치인의 편집 사진을 일반 정치 키워드에도 광범위하게 태깅해두기
# 때문. 이 경로(entity 없는 일반 소재 검색)는 애초에 "특정 인물을 담지
# 않은 사진"이 전제라, 무관한 기사에 실제 정치 지도자 얼굴이 실리면 본인
# 관련 기사로 오인될 위험이 스톡사진 재사용보다 훨씬 크다. 위키미디어
# 파일명 블록리스트(_WIKI_TITLE_BLOCKLIST)와 같은 패턴 — 새 사례가 나오면
# 추가한다.
_PIXABAY_NAME_BLOCKLIST = {
    "trump", "biden", "putin", "xi jinping", "zelensky", "zelenskyy",
    "modi", "macron", "netanyahu", "kim jong un", "kim jong-un",
    "obama", "boris johnson", "keir starmer",
}


def _hit_has_blocked_name(hit: dict, allow: set) -> bool:
    tags = (hit.get("tags") or "").lower()
    return any(name in tags for name in _PIXABAY_NAME_BLOCKLIST if name not in allow) or _hit_has_brand(hit)


# 2026-10-25 실사고(id=318778 — 중앙아프리카공화국 시위 기사에 빈티지 "SHELL" 주유기 사진, 사용자 "중앙
# 아프리카 공화국 기사에 로열 더치 쉘 주유기?"): 이 경로는 일반 소재 키워드(유가·시위 등)로 스톡사진을
# 고르는데, 태그에 기업명이 박힌 사진은 특정 기업 광고처럼 보이고 기사 내용과도 무관하다. 태그에
# 기업·상표명이 있으면 후보에서 뺀다. "shell"(조개껍질)·"apple"(과일)처럼 일반 단어와 겹치는 이름은
# 연료·기기 단어가 같이 있을 때만 상표로 본다.
_PIXABAY_BRAND_TAGS = {
    "exxon", "exxonmobil", "chevron", "texaco", "bp", "aral", "esso", "mcdonalds", "mcdonald's", "starbucks",
    "coca cola", "coca-cola", "pepsi", "nike", "adidas", "tesla", "ikea", "walmart", "amazon", "google",
    "facebook", "instagram", "samsung", "huawei", "microsoft", "volkswagen", "bmw", "mercedes", "toyota",
}
_PIXABAY_AMBIGUOUS_BRANDS = {
    "shell": {"petrol", "gas", "gasoline", "fuel", "pump", "station", "filling", "oil", "diesel"},
    "apple": {"iphone", "mac", "macbook", "ipad", "logo", "store", "technology", "smartphone"},
    "total": {"petrol", "gas", "fuel", "pump", "station", "oil"},
}


def _hit_has_brand(hit: dict) -> bool:
    tags = {t.strip().lower() for t in (hit.get("tags") or "").split(",")}
    if tags & _PIXABAY_BRAND_TAGS:
        return True
    return any(b in tags and tags & ctx for b, ctx in _PIXABAY_AMBIGUOUS_BRANDS.items())


def pick_safe_pixabay_hit(hits: list, allow_name: str = ""):
    """Pixabay 검색 결과 중 (1) 블록리스트 인물이 안 나오고 (2) 최근 4일
    (db.PIXABAY_REUSE_HOURS) 내 다른 기사에 안 쓰인 것을 우선 선택한다. 인물 필터를 통과하는 후보가
    하나도 없으면(드묾) 어쩔 수 없이 필터 없이 진행하되 로그를 남긴다 —
    그 경우에도 최근 재사용 체크는 유지한다.

    allow_name: 이 기사의 실제 대상 인물(entity)이 있으면 넘긴다 — 블록리스트
    인물이라도 이 값과 일치하면 걸러내지 않는다. "트럼프 기사엔 트럼프 사진이
    맞다"(2026-09-22 사용자 지적) — 블록리스트는 "이 경로가 원래 인명을 안 쓰는
    일반 검색인데 엉뚱한 정치인이 섞여 나오는" 경우만 막으려는 것이지, 그
    인물 본인에 대한 기사까지 막으려는 게 아니다."""
    if not hits:
        return None
    allow_low = (allow_name or "").lower().replace("-", " ")
    allow = {name for name in _PIXABAY_NAME_BLOCKLIST if allow_low and (name in allow_low or allow_low in name)}
    candidates = [h for h in hits if not _hit_has_blocked_name(h, allow) and not is_unfit_stock(h.get("tags", ""))] \
        or [h for h in hits if not _hit_has_blocked_name(h, allow)]
    if not candidates:
        print("  ⚠️ 모든 후보가 인물 블록리스트에 걸림 — 필터 없이 진행")
        candidates = hits
    try:
        used = db.pixabay_ids_used_recently([h.get("id") for h in candidates])
    except Exception as e:
        print(f"  ⚠️ 최근 사용 이미지 확인 실패(그냥 진행): {e}")
        return candidates[0]
    for h in candidates:
        if str(h.get("id")) not in used:
            return h
    print(f"  ⚠️ 후보 {len(candidates)}개 전부 최근 {db.PIXABAY_REUSE_HOURS // 24}일 내 사용됨 — 1등 그대로 사용")
    return candidates[0]


def wikipedia_lead_file(name: str, occupation: str = "") -> str:
    """영어 위키백과에서 "이름 직업"으로 인물 문서를 찾아 그 문서 대표 사진의 파일명("File:…")을 돌려준다. 없으면 "".
    2026-11-18: 커먼즈를 이름으로만 검색하면 동명이인(배우 Aaron Pierre 대신 축구 선수)이 나왔다 — 위키백과는
    동명이인을 문서로 구분하고 대표 사진은 편집자가 고른 본인 초상이다. 문서 제목이 이름으로 시작할 때만 쓴다."""
    try:
        h = {"User-Agent": "NewsFinalBot/1.0 (+https://newsfinal.co.kr)"}
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=h, timeout=15, params={
            "action": "query", "list": "search", "srsearch": f"{name} {occupation}".strip(), "srlimit": 5, "format": "json"})
        titles = [x["title"] for x in (r.json().get("query") or {}).get("search") or []]
        n = name.lower()
        # 이름과 같은 문서 > "이름 (직업)" 동명이인 문서 > 이름으로 시작하는 문서("Xi Jinping Thought" 같은 건 마지막)
        # 검색 순위(직업 포함 검색)대로 "이름" 또는 "이름 (…)" 문서의 첫 번째 — 이름과 똑같은 문서만 고르면
        # 동명이인 문서가 뽑혔다("Aaron Pierre"=축구 선수, 배우는 "Aaron Pierre (actor)")
        pick = next((t for t in titles if t.lower() == n or t.lower().startswith(n + " (")), None)
        if not pick:
            return ""
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=h, timeout=15, params={
            "action": "query", "titles": pick, "prop": "pageimages", "piprop": "name", "format": "json"})
        page = next(iter((r.json().get("query") or {}).get("pages", {}).values()), {})
        return f"File:{page['pageimage']}" if page.get("pageimage") else ""
    except Exception as e:
        print(f"  ⚠️ 위키백과 대표 사진 조회 실패: {e}")
        return ""


def parse_person_and_keywords(text: str) -> tuple:
    """'인물: X\n키워드: a, b' 응답 → (인물 영문명 또는 "", 검색어). 형식이 어긋나면 첫 줄을 키워드로 본다."""
    person, query = "", ""
    for line in (text or "").strip().splitlines():
        line = line.strip().strip("*").strip()
        if line.startswith("인물:"):
            v = line[3:].strip().strip('"')
            name, _, occ = v.partition("|")
            name, occ = name.strip(), occ.strip().lower()
            if name and name not in ("없음", "none", "None", "-") and re.fullmatch(r"[A-Za-z][A-Za-z .'\-]{2,60}", name):
                # 직업을 붙여 찾는다 — 이름만으로는 동명이인이 나왔다(2026-11-18: 배우 Aaron Pierre 대신 축구 선수,
                # 호주 독버섯 살인범 Erin Patterson 대신 군인). 형식: "이름|직업" (직업이 없거나 이상하면 이름만)
                person = name + (f"|{occ}" if re.fullmatch(r"[a-z]{3,20}", occ or "") else "")
        elif line.startswith("키워드:"):
            query = line[4:].strip()
    if not query and text and "인물:" not in text:
        query = text.strip().split("\n")[0]
    return person, query.replace(",", " ").strip()[:100]


# ── 인물 사진 검증(2026-11-30) ─────────────────────────────────────────────
# 실사고: id=331726 스페인 총선 기사에 본문에 없는 인물(아다 콜라우) 사진, id=331597 호주 빅토리아주 선거 기사는
# 사진 없음. 원인 — 사진은 첫 게시 때 한 번만 고르고, ① 고른 사진의 인물이 기사에 나오는지 검사가 없었으며
# ② 이후 갱신(병합)은 본문만 붙이고 사진은 다시 보지 않았다.
_PERSON_INFO_CACHE: dict = {}


def _strip_accents(t: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def _wiki_person_info(name: str):
    """영어 위키백과·위키데이터로 (사람 여부 True/False/None=모름, 한글 문서 제목) 를 돌려준다. 결과는 캐시."""
    if name in _PERSON_INFO_CACHE:
        return _PERSON_INFO_CACHE[name]
    res = (None, "")
    try:
        h = {"User-Agent": "NewsFinalBot/1.0 (+https://newsfinal.co.kr)"}
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=h, timeout=15, params={
            "action": "query", "titles": name, "redirects": 1, "prop": "pageprops|langlinks",
            "ppprop": "wikibase_item", "lllang": "ko", "format": "json"})
        page = next(iter((r.json().get("query") or {}).get("pages", {}).values()), {})
        qid = (page.get("pageprops") or {}).get("wikibase_item")
        ko = ((page.get("langlinks") or [{}])[0].get("*") or "")
        if qid:
            w = requests.get("https://www.wikidata.org/w/api.php", headers=h, timeout=15, params={
                "action": "wbgetentities", "ids": qid, "props": "claims", "format": "json"})
            claims = ((w.json().get("entities") or {}).get(qid) or {}).get("claims") or {}
            kinds = {((c.get("mainsnak") or {}).get("datavalue") or {}).get("value", {}).get("id")
                     for c in claims.get("P31", [])}
            res = (("Q5" in kinds), ko)
    except Exception as e:
        print(f"  ⚠️ 인물 여부 조회 실패({name}): {e}")
        return (None, "")   # 실패는 캐시하지 않는다
    _PERSON_INFO_CACHE[name] = res
    return res


def photo_subject_ok(name: str, text: str) -> bool:
    """사진의 피사체 이름이 기사 글(제목+본문)에 나오는지. 사람이 아니거나 모르면 True(막지 않음).
    사람이면 영어 성(姓) 또는 한글 위키 문서명의 마지막 낱말(성·이름 표기)이 글에 있어야 통과."""
    name = (name or "").split("|")[0].strip()
    if not name or not text:
        return True
    is_human, ko = _wiki_person_info(name)
    if is_human is not True:
        return True
    low = _strip_accents(text).lower()
    # 영어 이름 낱말(성·이름 4자 이상) 중 하나라도 글에 있으면 통과 — 한글 기사엔 "제시 윌슨(Jess Wilson)"처럼 병기가 흔하다
    if any(len(w) >= 4 and w in low for w in (_strip_accents(x).lower() for x in name.split())):
        return True
    # 한글 위키 문서명의 낱말(괄호 설명 제외) 중 2글자 이상 하나라도, 아니면 붙여 쓴 전체 이름이 글에 있으면 통과
    ko_words = re.sub(r"\(.*?\)", "", ko).split() if ko else []
    if any(len(w) >= 2 and w in text for w in ko_words):
        return True
    if not ko_words:
        return True   # 한글 위키 문서가 없으면 표기를 맞춰 볼 근거가 없다 — 막지 않는다
    return "".join(ko_words) in text.replace(" ", "")


def _subject_from_image_url(url: str) -> str:
    """R2 파일명 'wiki_Ada_Colau(_날짜).jpg' → 'ada colau'. 위키 사진이 아니면 ''."""
    m = re.search(r"/wiki_([^/]+?)(?:_\d{8})?\.[a-z]+$", url or "", re.I)
    return m.group(1).replace("_", " ").strip().title() if m else ""


def refresh_image_if_needed(art_id: int, title: str, body: str, call_gemini_fn) -> None:
    """갱신(병합)된 기사의 사진을 다시 점검한다 — 사진이 없거나 위키 인물 사진의 인물이 글에 없으면 새로 고른다.
    새로 못 찾으면 기존 사진은 그대로 둔다(이름 표기 차이 오탐 때문)."""
    try:
        r = requests.get(db._url(), headers=db._headers(), timeout=10,
                         params={"select": "image_url,image_credit", "id": f"eq.{art_id}"})
        row = (r.json() or [{}])[0] if r.status_code in (200, 206) else {}
        old = row.get("image_url") or ""
        if old and photo_subject_ok(_subject_from_image_url(old), f"{title}\n{body}"):
            return
        new_url, new_credit = fetch_article_image(title, body, "", call_gemini_fn)
        if not new_url or new_url == old:
            return   # 새로 못 찾으면 그대로 둔다(이름 표기 차이로 멀쩡한 사진이 오탐될 수 있어 자동 삭제는 하지 않음)
        fields = {"image_url": new_url or "", "image_credit": new_credit or ""}
        pr = requests.patch(f"{db._url()}?id=eq.{art_id}", headers=db._headers(), json=fields, timeout=15)
        if pr.status_code in (200, 204):
            db.mirror_article_update(art_id, fields)
            print(f"  🖼️ [사진 재점검] id={art_id}: {old[-40:] or '(없음)'} → {new_url[-40:] or '(없음)'}")
    except Exception as e:
        print(f"  ⚠️ [사진 재점검] 실패 id={art_id}: {e}")


def fetch_article_image(title: str, body: str, entity: str, call_gemini_fn) -> tuple:
    """기사 이미지를 찾는다. 반환: (image_url, image_credit).

    entity(기사의 핵심 고유명사, 보통 keyword_en이나 트렌드 그룹의 대표
    영문 키워드)가 있으면 위키미디어 커먼즈에서 먼저 찾고, 없으면 Pixabay
    일반 스톡사진으로 대체한다. call_gemini_fn은 호출 스크립트 자신의
    call_gemini(prompt, max_tokens=..., start_tier=...) 래퍼.

    단, entity가 _WIKIMEDIA_UNRELIABLE_ENTITIES에 있으면 위키미디어를
    건너뛰고 바로 Pixabay 경로로 간다(위 주석 참고).
    """
    _text = f"{title}\n{body}"
    # 2026-11-30 사용자 지시(id=333728 에볼라 기사에 추이 그래프): 질병·감염병 기사는 커먼즈에 사진 대신 그래프·지도뿐이라
    # 위키 단계(사건명·인물)를 건너뛰고 Pixabay 일반 사진으로 직행한다.
    _disease = bool(re.search(r"에볼라|콜레라|감염병|전염병|바이러스|엠폭스|홍역|독감|팬데믹|역병|방역|확진|사망자|질병|질환|말라리아|뎅기|결핵|HIV|에이즈", title or ""))
    if entity and not _disease and entity.lower() not in _WIKIMEDIA_UNRELIABLE_ENTITIES:
        wiki_url, wiki_credit = fetch_wikimedia_image(entity)
        wiki_credit = credit_with_subject(wiki_credit, entity) if wiki_url else wiki_credit
        if wiki_url and not photo_subject_ok(entity, _text):
            print(f"  ⛔ 사진 인물이 기사에 없음 → 위키 사진 제외: {entity}")
            wiki_url = ""
        if wiki_url:
            # 2026-09-07 실사고(id=140160): 위키미디어 경로만 store_image()를
            # 거치지 않고 upload.wikimedia.org 원본 URL을 그대로 반환하고
            # 있었다 — Pixabay 경로(아래)는 이미 R2 저장+재압축을 거치는데
            # 위키미디어만 이 구조적 최적화에서 빠져 있었다.
            try:
                from image_store import store_image
                stored_url = store_image(wiki_url, key_hint=f"wiki_{entity}")
            except Exception as e:
                print(f"  ⚠️ 위키미디어 이미지 R2 저장 실패, 원본 URL 사용: {e}")
                stored_url = wiki_url
            print(f"  🖼️ 위키미디어 커먼즈 이미지 사용: {entity}")
            return (stored_url or wiki_url), (wiki_credit or "")

    if not PIXABAY_API_KEY:
        return "", ""
    if _disease:
        # 사용자 지시: 검사·백신·주사 같은 흔한 의료 사진 풀에서 기사별 seed로 하나 고른다(Gemini 키워드 호출도 생략)
        _pool = ["vaccine injection syringe", "medical test laboratory sample", "doctor patient hospital", "virus test tube laboratory", "health worker protective suit"]
        _u = fetch_seeded_pixabay_image(_pool, sum(map(ord, title or "")), "disease")
        if _u:
            return _u, "이미지 출처: Pixabay (기사 내용과 직접 관련 없는 예시 이미지)"
    # 2026-11-18 사용자 제보(id=326605 로버트 패틴슨 007 낙점 기사에 빈 극장, id=326456 트럼프·시진핑·푸틴 3자
    # 회담에 회의실 직장인 스톡사진): 위 위키 단계는 entity(keyword_en) 하나로만 찾는데, keyword_en이 사건명
    # ("APEC Trilateral Summit")이거나 비어 있으면(재검증 경로 reverify_held는 "") 인물 사진을 못 찾고 여기로 온다.
    # 키워드를 묻는 같은 호출에서 중심 인물 영문 이름도 받아 위키 인물 사진을 먼저 찾는다(호출 수 그대로).
    prompt = f"""아래 뉴스 기사에 대해 두 줄로 답하세요.
1줄: "인물: " 뒤에 기사의 중심 인물 1명의 영문 이름(위키백과 표기)과 " | " 뒤에 직업 영문 한 단어(예: "인물: Xi Jinping | politician", "인물: Aaron Pierre | actor"). 특정 인물이 중심이 아니면 "인물: 없음".
2줄: "키워드: " 뒤에 이미지 검색용 영문 키워드 2~3개(일반적인 시각 소재, 예: oil refinery, stock market, container port).
키워드에는 인명·기업명·구체적 지명을 넣지 마세요.

제목: {title}
본문 앞부분: {(body or "")[:300]}"""
    kw = call_gemini_fn(prompt, max_tokens=60, start_tier=4)
    if not kw:
        return "", ""
    person, query = parse_person_and_keywords(kw)
    name, _, occ = person.partition("|")
    if name and (_disease or not photo_subject_ok(name, _text)):
        print(f"  ⛔ 사진 인물이 기사에 없음 → 위키 사진 제외: {name}")
        person, name = "", ""
    if name and name.lower() != (entity or "").lower():
        # 위키백과 문서 대표 사진 우선(동명이인 구분), 없으면 커먼즈를 "이름 직업"으로 — 이름만으로 다시 찾으면
        # 동명이인으로 돌아간다(실측).
        lead = wikipedia_lead_file(name, occ)
        wiki_url, wiki_credit = fetch_wikimedia_image(name, file_title=lead) if lead else (None, None)
        wiki_credit = credit_with_subject(wiki_credit, name) if wiki_url else wiki_credit
        # 2026-11-30 실사고(id=329168 브라질 보건 담당자 기사에 미 해군 수병 사진): 위키백과 문서가 없는 인물은
        # 커먼즈 이름 검색이 동명이인을 집어온다 — 문서가 있는 인물만 위키 사진을 쓰고 아니면 Pixabay로 넘긴다.
        person = name
        if wiki_url:
            try:
                from image_store import store_image
                stored_url = store_image(wiki_url, key_hint=f"wiki_{person}")
            except Exception as e:
                print(f"  ⚠️ 위키미디어 이미지 R2 저장 실패, 원본 URL 사용: {e}")
                stored_url = wiki_url
            print(f"  🖼️ 위키미디어 커먼즈 인물 사진 사용: {person}")
            return (stored_url or wiki_url), (wiki_credit or "")
    if not query:
        return "", ""
    try:
        res = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": PIXABAY_API_KEY,
                "q": query,
                "image_type": "photo",
                "safesearch": "true",
                "per_page": 10,
            },
            timeout=15
        )
        if res.status_code == 200:
            hits = filter_foreign_place_hits(
                res.json().get("hits", []), allowed_countries_from_text(f"{title} {body}"), query
            )
            if hits:
                pick = pick_safe_pixabay_hit(hits, allow_name=entity)
                # webformatURL(최대 640px) 사용 — largeImageURL(1280px)은 히어로
                # 이미지 표시 크기(max-height:420px)에 과잉이라 R2 용량만 낭비.
                raw_url = pick.get("webformatURL", "") or pick.get("largeImageURL", "")
                # 2026-09-08 사용자 지적(id=140448, 과테말라 가수 파올라 페를롭
                # 기사에 무관한 여성 기타리스트 스톡사진이 붙음 — "저 사진이
                # 파올라 페를롭 본인이 아니니까"): 이 경로는 프롬프트 자체가
                # "인명·기업명·구체적 지명은 제외"하고 일반 시각 소재 키워드로만
                # 검색하므로, 이 함수가 고른 사진은 애초에 기사 속 특정 인물·
                # 사건을 담은 사진일 수가 없다(위키미디어 경로처럼 개체명으로
                # 찾은 게 아님). 특정 인물 기사에 실리면 마치 본인 사진처럼
                # 오인될 위험이 있으므로 명확히 면책 문구를 credit에 넣는다.
                disclaimer = "이미지 출처: Pixabay (기사 내용과 직접 관련 없는 예시 이미지)"
                # Pixabay 이미지 URL은 ~24시간 후 만료되는 임시 URL이라
                # R2에 영구 저장해서 링크가 안 깨지게 한다(image_store.py 참조).
                # key_hint를 검색어가 아니라 photo id로 고정 — 같은 사진이 다른
                # 검색어로 다시 뽑혀도 R2에 중복 저장되지 않고 같은 파일로
                # 수렴한다(image_store.py의 "같은 대상은 같은 키" 원칙 그대로).
                key_hint = f"article_pixabay_{pick.get('id')}"
                try:
                    from image_store import store_image
                    stored = store_image(raw_url, key_hint=key_hint)
                    return stored, (disclaimer if stored else "")
                except Exception as e:
                    print(f"  ⚠️ R2 저장 실패, 원본 URL 사용: {e}")
                    return raw_url, disclaimer
        else:
            print(f"  ⚠️ Pixabay {res.status_code}: {res.text[:100]}")
    except Exception as e:
        print(f"  ⚠️ Pixabay 실패: {e}")
    return "", ""
