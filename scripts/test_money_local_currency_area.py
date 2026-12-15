"""2026-12-12 id=341191(클러치 115M·1.24B = 캐나다달러가 미국 달러로 발행)·341192(493,000 square feet가 49만 3000제곱미터로 발행) 회귀 테스트."""
import ai_digest as d

# 1) 캐나다 매체의 접두 없는 $ → 캐나다달러
assert d.local_dollar_ko("https://globalnews.ca/news/12186198/clutch-unicorn-used-cars/") == "캐나다달러"
assert d.local_dollar_ko("https://betakit.com/clutch-becomes-a-unicorn/") == "캐나다달러"
assert d.local_dollar_ko("https://www.abc.net.au/x") == "호주달러"
assert d.local_dollar_ko("https://techcrunch.com/x") == ""
assert d.local_dollar_ko("https://fortune.com/a.canada") == ""
t = d.annotate_money("raised a $115 million round at a $1.24 billion valuation", "캐나다달러")
assert "$115 million[1억1500만 캐나다달러]" in t, t
assert "$1.24 billion[12억4000만 캐나다달러]" in t, t
assert "US$" not in t
# 명시 접두(US$)는 미국 달러 그대로
u = d.annotate_money("US$50 million", "캐나다달러"); assert "캐나다달러" not in u and "달러" in u, u
# 미국 매체는 종전대로
assert "캐나다" not in d.annotate_money("$115 million")

# 모델이 "달러"로 줄여 쓰면 검증에서 그 불릿이 삭제된다
cand = [{"title_en": "Clutch raises $115 million", "url": "https://globalnews.ca/x", "full_text": "valuation of $1.24 billion"}]
allowed = d._allowed_money(cand)
body = "[클러치, 투자 유치]\n- 클러치가 1억 1500만 달러 투자를 유치했다.\n- 기업 가치는 12억 4000만 캐나다달러다."
out, dropped, n = d.strip_unverified_money(body, allowed)
assert dropped, "달러로 줄인 금액은 삭제돼야 함"

# 2) 면적: 제곱피트 → 제곱미터 환산 병기, 모델이 환산 없이 쓴 값은 삭제
a = d.annotate_money("nine buildings of about 493,000 square feet each, on 1,351 acres")
assert "493,000 square feet[4만5801 제곱미터]" in a and "1,351 acres[546만7303 제곱미터]" in a, a
cand = [{"title_en": "SpaceX campus", "url": "https://x.com/a", "full_text": "nine buildings of about 493,000 square feet each"}]
allowed = d._allowed_money(cand)
bad = "[스페이스X 캠퍼스]\n- 건물은 각각 약 49만 3000제곱미터 규모다."
out, dropped, n = d.strip_unverified_money(bad, allowed)
assert dropped, "환산 없이 단위만 바꾼 면적은 삭제돼야 함"
print("ok")

# 3) "(원문 2, 원문 12)" 반복 표기도 태그로 인식해 지운다 (337129, 12/6)
import ai_digest as d2
cl, tags = d2.split_source_tags("[A사, 투자 유치] (원문 2, 원문 12)\n- 내용이다.")
assert cl.startswith("[A사, 투자 유치]") and "원문" not in cl and list(tags.values()) == [[2, 12]], (cl, tags)
cl, _ = d2.split_source_tags("[B사] (원문 3, 7)\n- x"); assert "원문" not in cl
print("ok2")

# 4) 요일→날짜: 코드가 계산해 병기 (340128 FBI·MI6 하루 밀림), 퍼센트 오타 (336843 "54폭"·340131 "프러센트")
from datetime import date
t = d2.annotate_weekdays("FBI warned on Saturday and said Friday.", date(2026, 12, 8))   # 12/8은 화요일
assert "Saturday[12월 5일(토)]" in t and "Friday[12월 4일(금)]" in t, t
assert d2.annotate_weekdays("due next Saturday", date(2026, 12, 8)) == "due next Saturday"
assert d2.annotate_weekdays("on Tuesday", date(2026, 12, 8)) == "on Tuesday[12월 8일(화)]"
assert d2.fix_percent_typos("점유율 54폭, 20.5프러센트 올랐고 폭락 3폭우") == "점유율 54%, 20.5퍼센트 올랐고 폭락 3폭우"
print("ok3")

# 5) 병기 대괄호 누출 정리 (341781, 12/13): "2000엔(S$16[16 싱가포르달러])"·"5억 달러[5억 달러]"
assert d2.strip_leaked_annotations("2000엔(S$16[16 싱가포르달러])") == "2000엔(16 싱가포르달러)"
assert d2.strip_leaked_annotations("5억 달러[5억 달러] 이상") == "5억 달러 이상"
assert d2.strip_leaked_annotations("on Saturday[12월 5일(토)] said") == "on 12월 5일(토) said"
assert d2.strip_leaked_annotations("대괄호 없는 문장[참고]") == "대괄호 없는 문장[참고]"
print("ok4")
# 343331/343332 (12/15): 고유명사 오표기 교정
assert d2.fix_known_names("구글 지미니 에이전트") == "구글 제미나이 에이전트"
assert d2.fix_known_names("디지털 은행 모조가 투자") == "디지털 은행 몬조가 투자"
assert d2.fix_known_names("모조 은행은") == "몬조 은행은"
assert d2.fix_known_names("모조품 판매") == "모조품 판매"
print("ok5")
