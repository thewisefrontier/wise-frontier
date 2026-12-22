# 2026-12-17 팩트체크 회귀: 343613 제미니·오펜AI, 343616 로블롭·Measures·"2026년 경부터 경까지", 343617 스피이크시티·메들랜즈, 343614 트라이브 캐피털
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from ai_digest import fix_known_names as f
assert f("제미니 챗봇과 오펜AI") == "제미나이 챗봇과 오픈AI"
assert f("로블롭은 추가 보안 Measures를") == "로블로은 추가 보안 조치를"
assert f("유출 시점은 2026년 경부터 경까지이며 한국 법인은 공지") == "한국 법인은 공지"
assert f("스피이크시티·뉴 메들랜즈·트라이브 캐피털") == "스피크이지·뉴 메도랜즈·스라이브 캐피털"
assert f("지미니와 제미나이") == "제미나이와 제미나이"
print("ok")
# 343616 OK저축은행: 국내 출처 소식의 "(현지시간)" 삭제, 해외 소식은 유지
from ai_digest import strip_domestic_local_time
cands = [{"url": "https://www.dailysecu.com/a", "title_en": "OK저축은행 유출"}, {"url": "https://x.com/a", "title_en": "Swee Lee breach"}]
body = "[OK저축은행]\n- 16일(현지시간) 제공했다.\n\n[Swee Lee]\n- 16일(현지시간) 밝혔다."
out, n = strip_domestic_local_time(body, {"[OK저축은행]": [1], "[Swee Lee]": [2]}, cands)
assert n == 1 and "16일 제공" in out and "16일(현지시간) 밝혔다" in out
print("ok2")
# 2026-12-18 343721·343724·343726 회귀
from ai_digest import foreign_words
assert f("대만적체전력제조(TSMC)가 담당, 알 알파벳, 상원은비은행위원회") == "TSMC가 담당, 알파벳, 상원 은행위원회"
assert f("헝가리의 한 öntözőrendszer 제어") == "헝가리의 한 관개 시스템 제어"
assert foreign_words("Z-Alliance가 öntözőrendszer와 Orlen") == ["öntözőrendszer"]
assert foreign_words("오를렌 Orlen Płock") == ["Płock"]
print("ok3")
# 2026-12-19 343911·343914
import ai_digest as _a
_t="클레이레이크 캐피털과 우엉가리 현안"
for _rx,_ko in _a._NAME_FIXES: _t=_rx.sub(_ko,_t)
assert _t=="클리어레이크 캐피털과 헝가리 현안",_t
print("ok4")
# 2026-12-20 344819 프렘지 인베스트
_t="프리미 투자, 아시아나 펀드"
for _rx,_ko in _a._NAME_FIXES: _t=_rx.sub(_ko,_t)
assert _t=="프렘지 인베스트, 아시아나 펀드",_t
print("ok5")
# 2026-12-21 345820·345821·345823
_t="오픈인은 발표, 오픈아이의 논문, 앤토니 스카라무치, 벤처 덤프 금융, 마하슈트라 은행"
for _rx,_ko in _a._NAME_FIXES: _t=_rx.sub(_ko,_t)
assert _t=="오픈AI는 발표, 오픈AI의 논문, 앤서니 스카라무치, 벤처 부채 금융, 마하라슈트라 은행",_t
print("ok6")
# 2026-12-22 346449·346450·346452
_t="회외 외부가 피해, 첨단 소 소재, 이전 투에 이어, 이번 행에서는"
for _rx,_ko in _a._NAME_FIXES: _t=_rx.sub(_ko,_t)
assert _t=="회사 외부가 피해, 첨단 소재, 이전 투자에 이어, 이번 행사에서는",_t
print("ok7")
