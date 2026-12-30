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
# 2026-12-24 346986 건라(Gundla→Gunra)·덴마크어 잔존 문장
_t="건라(Gundla)가 공격"
for _rx,_ko in _a._NAME_FIXES: _t=_rx.sub(_ko,_t)
assert _t=="건라(Gunra)가 공격",_t
_b="회사는 차단했다. 경영진은 시스템의 uretmæssige adgang을 즉각 차단하고 berørte medarbejdere에게 당부했다. Płock 공장이 멈췄다."
_o=_a.strip_untranslated_sentences(_b)
assert "uretmæssige" not in _o and "Płock 공장이 멈췄다." in _o and "회사는 차단했다." in _o,_o
print("ok8")
# 2026-12-24 346982 Petrichor·346985 Paul Henreid
_t="페트리코가 투자, 페트리코르는 유지, 폴 헌레이드"
for _rx,_ko in _a._NAME_FIXES: _t=_rx.sub(_ko,_t)
assert _t=="페트리코르가 투자, 페트리코르는 유지, 폴 헨리드",_t
print("ok9")
# 2026-12-25 347452 Allan Ramsay 알랭->앨런
_t="알랭 램지의 제자"
for _rx,_ko in _a._NAME_FIXES: _t=_rx.sub(_ko,_t)
assert _t=="앨런 램지의 제자",_t
print("ok10")
# 2026-12-27 348851 너다니엘·348854 신번번호·348856 current ratio를 당좌비율로
assert f("너다니엘 호손과 신번번호") == "너새니얼 호손과 신분증 번호"
assert f("유동자산과 유동부채 간의 균형을 나타내는 약 1.0배의 당좌비율") == "유동자산과 유동부채 간의 균형을 나타내는 약 1.0배의 유동비율"
assert f("당좌비율은 0.9배") == "당좌비율은 0.9배"
print("ok11")
# 2026-12-28 349376 Cohere를 코어로, 349380 Electrolux Australia를 오스트리아로
assert f("인공지능 기업 코어에 대한 투자") == "인공지능 기업 코히어에 대한 투자"
assert f("일렉트로룩스 오스트리아 온라인 스토어") == "일렉트로룩스 호주 온라인 스토어"
print("ok12")
# 2026-12-29 349558 바첼러 논문·카오스 컴퓨터 클럽·공상은행·"(원문 8 · SpaceX)" 잔여 표기
assert f("바첼로스 논문으로 작성") == "학사 논문으로 작성"
assert f("카이오스 컴퓨터 클럽과 카이오스 커뮤니케이션 콩그레스") == "카오스 컴퓨터 클럽과 카오스 커뮤니케이션 콩그레스"
assert f("[학생 2명 해킹] (원문 8 · SpaceX)") == "[학생 2명 해킹]"
assert f("공업상업은행, 농업은행") == "공상은행, 농업은행"
print("ok13")
# 2026-12-30 349675 Jefferies를 제퍼리로, 349680 "16일과 서 24일 사이", 349681 "회에서 식사를"(회사 누락)
assert f("증권사 제퍼리에는 2027년을 선정") == "증권사 제프리스는 2027년을 선정"
assert f("16일과 서 24일 사이에 발생") == "16일과 24일 사이에 발생"
assert f("회에서 식사를 제공받지 않는") == "회사에서 식사를 제공받지 않는"
print("ok14")
