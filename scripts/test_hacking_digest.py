# -*- coding: utf-8 -*-
"""오늘의 해킹: 다른 사건이 공통 낱말로 묶이지 않고, 어제 다룬 사건은 다시 걸리는지. 실행: python scripts/test_hacking_digest.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ai_digest as d  # noqa: E402

t = d.TOPICS["hacking"]
kw = lambda s: d._topic_kw(t, {"title_en": s})  # noqa: E731

# 서로 다른 사건: 공통 낱말(hackers·data·breach)만 겹치면 묶이면 안 된다
assert len(kw("Hackers breach 1Password, steal customer data") & kw("Hackers steal Danish CPR registry data in breach")) < 2
# 같은 사건(다음 날 다른 매체): 고유어 2개 이상 겹쳐 재게시로 걸려야 한다
assert len(kw("CJ올리브영 해킹, 고객 개인정보 유출") & kw("CJ올리브영 업무시스템 해킹으로 790명 유출")) >= 1
assert len(kw("1Password confirms breach of internal vault systems") & kw("1Password says hackers accessed internal vault")) >= 2

# 키워드: 'breach of restraining order'·'Lifehacker'는 안 걸린다
assert not d._matches(t, {"title_en": "Man jailed for breach of restraining order"})
assert not d._matches(t, {"title_en": "Lifehacker picks the best laptops"})
assert d._matches(t, {"title_en": "Ransomware gang hits hospital chain"})

# 11/26 시험에서 한 덩어리가 됐던 서로 다른 사건들
assert len(kw("랜섬웨어 조직 에베레스트, 코스닥 상장사 \"고영테크놀러지 해킹\" 주장…28일 데이터 공개 예고")
           & kw("코스닥 상장사 팸텍, 랜섬웨어 공격 당해…주주·임직원 개인정보 유출 KISA 신고")) < 2
assert len(kw("[단독] 가상자산 전문매체 토큰포스트 해킹…회원정보·지갑 주소·토큰 거래 내역까지 유출 정황")
           & kw("[단독] 다우키움그룹 계열사 이머니 ‘엑스원’ 해킹 정황…고객 개인정보 유출")) < 2

# 이전 연재 소제목과 같은 사건은 뺀다, 다른 사건은 둔다
d._prev_cache[t["key"]] = [{"summary_ko": "[비밀번호 관리 업체 1Password 백엔드 시스템 해킹으로 고객 정보 유출]\n- a"}]
body = "[1Password 백엔드 해킹 추가 조사 결과 공개]\n- x\n\n[전북은행 AI 에이전트 해킹]\n- y"
out, dropped = d.drop_previous_events(t, body)
assert dropped == ["[1Password 백엔드 해킹 추가 조사 결과 공개]"] and "전북은행" in out, (out, dropped)
d._prev_cache.clear()

# 외국 문자·잘못된 만 단위 불릿 삭제
out, dropped = d.drop_bad_lines("[a]\n- 한전ON 고객 65048만명\n- 10월에 880万명\n- BGP 하이ジャッキング\n- 정상 문장이다.")
assert len(dropped) == 3 and "정상" in out, dropped

# 쓴 원문 제목: 소제목이 가리킨 원문의 묶음만
cands = [{"_cluster_titles": ["A", "A2"]}, {"_cluster_titles": ["B"]}]
assert d.used_titles({"[x]": [1]}, cands) == ["A", "A2"]
assert d.used_titles({}, cands) == ["A", "A2", "B"]
print("OK")

# 인원·건수 표기
assert d.fix_counts("고객 650482명과 1520248명분, 8만6,611명, 1,000명, 2026년, 4000여 개") == \
    "고객 65만482명과 152만248명분, 8만6611명, 1000명, 2026년, 4000여 개", d.fix_counts("고객 650482명과 1520248명분, 8만6,611명, 1,000명, 2026년, 4000여 개")
print("OK2")

# 사건 묶기(Gemini 응답 흉내): T1·T3 합침, T2는 어제(Y1)와 같은 사건이라 제외
d.call_gemini = lambda *a, **k: "T1, T3\nT2, Y1\n"
d._prev_cache[t["key"]] = [{"summary_ko": "", "source_data": {"used_titles": ["CJ올리브영 해킹"]}}]
cs = [{"title_en": "1Password hacked", "_dup_count": 1}, {"title_en": "올리브영 고객정보 유출"}, {"title_en": "원패스워드 해킹"}, {"title_en": "KICC 해킹"}]
out = d.group_events(t, cs)
assert [c["title_en"] for c in out] == ["1Password hacked", "KICC 해킹"] and out[0]["_dup_count"] == 2, out
d._prev_cache.clear()
print("OK3")

# 소제목 중복 정리(Gemini 응답 흉내): T1·T3 같은 사건 → 불릿 많은 T3만, T2는 이전 연재(Y1)와 같은 사건
d.call_gemini = lambda *a, **k: "T1, T3\nT2, Y1\n"
# 12/3부터 AI가 지우라 해도 이전 소제목과 고유어 2개 이상 겹쳐야 지운다 → 이전 소제목도 '어제·사건'을 담는다
d._prev_cache[t["key"]] = [{"summary_ko": "[어제 사건 발생]\n- a", "source_data": {}}]
out, dropped = d.dedup_sections(t, "[빗썸 유출]\n- a\n\n[어제 사건]\n- b\n\n[빗썸 추가 유출]\n- c\n- d\n\n[KICC 해킹]\n- e")
assert dropped == ["[빗썸 유출]", "[어제 사건]"] and "[빗썸 추가 유출]" in out and "[KICC 해킹]" in out, (out, dropped)
d._prev_cache.clear()
print("OK4")

# 사고 아님(X) 제외, "(원문 26일)" 태그 제거
d.call_gemini = lambda *a, **k: "T1, T3\nX T2\n"
out = d.group_events(t, [{"title_en": "a 해킹"}, {"title_en": "개정안 발의"}, {"title_en": "a 해킹 후속"}, {"title_en": "b 해킹"}])
assert [c["title_en"] for c in out] == ["a 해킹", "b 해킹"], out
body, tags = d.split_source_tags("[바이낸스 복구] (원문 26일)\n- a\n\n[FIFA 해킹] (원문 3, 7)\n- b")
assert body.startswith("[바이낸스 복구]\n") and tags == {"[FIFA 해킹]": [3, 7]}, (body, tags)
print("OK5")

# 12/7 문단화: 불릿 4개 → 2+2 문단, 서두 제거, 소제목 유지. 스레드 파서는 불릿·문단 둘 다 읽는다.
p = d.bullets_to_prose("[A사 해킹]\n- 4일 발행된 소식에 따르면 A사가 뚫렸다.\n- 2다.\n- 3다.\n- 4다.\n\n[B사 유출]\n- 1다.\n- 2다.")
assert p == "[A사 해킹]\nA사가 뚫렸다. 2다.\n\n3다. 4다.\n\n[B사 유출]\n1다. 2다.", p
p = d.bullets_to_prose("[A]\n- 1다.\n- 2다.\n- 3다.\n- 4다.\n- 5다.\n- 6다.\n- 7다.")
assert p == "[A]\n1다. 2다. 3다.\n\n4다. 5다.\n\n6다. 7다.", p  # 7개 → 3문단(3+3+1 아니라 고르게)
import threads_digest as td  # noqa: E402
assert td.sections("[A사 해킹]\nA사가 뚫렸다. 2다.\n\n3다.") == [("A사 해킹", ["A사가 뚫렸다. 2다.", "3다."])]
assert td.sections("[A]\n- 1다.\n- 2다.") == [("A", ["1다.", "2다."])]
print("OK6")

# 12/8 기사 339757: 날짜만 지우면 "지난 도 임직원"·"경으로"·"부터 사이"가 남던 문제 — 조사/후치어가 붙은 날짜는 지우지 않는다
import datetime as _dt  # noqa: E402
_c = [{"title_en": "x", "published_at": "2026-12-07T01:00:00+00:00", "created_at": "2026-12-07 10:00"}]
for _txt in ("- 불과 9일 전인 지난 11월 27일에도 임직원 정보가 유출됐다.", "- 침입 시점은 11월 4일 경으로 확인됐다.", "- 지난 8월 29일부터 10월 8일 사이 접근했다."):
    _o, _r = d.strip_unsupported_dates("[a]\n" + _txt, {"[a]": [1]}, _c)
    assert not d.has_dangling_date(_o), _o
assert d.has_dangling_date("전인 지난 도 임직원") and d.has_dangling_date("시점은 경으로 확인") and d.has_dangling_date("29일부터 사이")
assert not d.has_dangling_date("지난 도시 개발 계획과 경기도 사이")
print("ok")

# 12/8: 스레드는 팩트체크(update_log '교차 확인') 뒤에만 — is_verified가 존재하고 게이트 순서가 맞는지(정적 확인)
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "threads_hacking_post.py"), encoding="utf-8").read()
assert "def is_verified" in _src and _src.index("is_verified(aid)") < _src.index("drop_covered(td.sections")

# 12/8 원문 URL 저장: 대표+같은 사건 묶음, 중복·비http 제외, 원문 번호 범위 밖 무시
c = [{"url": "https://a.kr/1", "title_ko": "한미약품 해킹", "_members": [{"url": "https://b.kr/2", "title_ko": "한미약품 유출"}, {"url": "https://a.kr/1", "title_ko": "한미약품 해킹"}]}, {"url": "internal://x"}]
assert d.used_sources({"[A사 해킹]": [1, 9], "[B]": [2]}, c) == [{"heading": "A사 해킹", "urls": ["https://a.kr/1", "https://b.kr/2"]}]
print("OK7")

# 12/16 343503: 법무부 소제목인데 "회사는", "유로폴과 유로폴의" (회귀)
_p = d.bullets_to_prose("[법무부 홈페이지 해킹]\n- 유출됐다.\n- 회사는 조치를 실시했다.\n- 유로폴과 유로폴의 조율.")
assert "법무부는 조치" in _p and "회사는" not in _p and "유로폴의 조율" in _p and "유로폴과 유로폴" not in _p

# 2026-12-22 비영어권 제목 키워드(롤렉스 Le Temps "vol de données" 누락)
import ai_digest as _a
_t = _a.TOPICS["hacking"]
assert _a._matches(_t, {"title_en": "Rolex, dernière victime d'une vague de vol de données sans précédent", "title_ko": ""})
assert _a._matches(_t, {"title_en": "Cyberaanval bij FOD Financiën treft 600.000 Belgen", "title_ko": ""})
assert not _a._matches(_t, {"title_en": "Solidarity wins election", "title_ko": ""})
print("multilang kw ok")

# 2027-01-01 팩트체크 재현
# (4) 괄호가 겹친 내부 태그(344821·343726)
body, tags = d.split_source_tags("[알디 해킹] (원문 18일(토) · Aldi)\n- a\n\n[법무부] (원문 16일(현지시간) · USDepartmentofJustice)\n- b\n\n[FIFA] (원문 3 · FIFA (Zurich))\n- c")
assert "원문" not in body and "[알디 해킹]\n" in body and "[법무부]\n" in body and "[FIFA]\n" in body, body

# (1)(2) 해커 주장 단정·원문에 없는 국가
cs = [{"title_en": "SEC data breach affects 155 users", "full_text": "Thailand's SEC said 155 users were affected."},
      {"title_en": "ShinyHunters claims theft of Roche patient records", "full_text": "Roche is investigating."},
      {"title_en": "US SEC confirms breach", "full_text": "The U.S. agency said."}]
b = "[미국 증권거래위원회 개인정보 노출]\n- 미국 증권거래위원회는 유출을 밝혔다.\n\n[로슈 환자 기록 290만건 유출]\n- 로슈의 기록이 유출됐다.\n\n[미국 증권거래위원회 해킹]\n- c"
tg = {"[미국 증권거래위원회 개인정보 노출]": [1], "[로슈 환자 기록 290만건 유출]": [2], "[미국 증권거래위원회 해킹]": [3]}
title, out, tg2, log = d.check_claims_and_countries("[오늘의 해킹] 미국 증권거래위원회 개인정보 노출", b, tg, cs)
assert "[증권거래위원회 개인정보 노출]\n- 증권거래위원회는" in out and "[미국 증권거래위원회 해킹]" in out, out
assert title == "[오늘의 해킹] 증권거래위원회 개인정보 노출", title
assert "[로슈 환자 기록 290만건 유출 — 해커 주장]" in out and tg2["[로슈 환자 기록 290만건 유출 — 해커 주장]"] == [2], (out, tg2)
assert d.add_claim_notes(out).count("해커 측 주장으로") == 1
assert d.claim_only({"title_en": "해커 \"고객 정보 탈취\" 주장…사실 확인 안 돼"}) and not d.claim_only({"title_en": "Acme confirms breach after hacker claims"})

# (3) 표기가 다른 같은 사건(349680)
dup = "[법무부 출입국 홈페이지 해킹]\n- 외국인 39만8000건이 유출됐다.\n\n[대한민국 출입국 웹사이트 침해]\n- 39만8000건이다.\n\n[관리헬스 공격 용의자 체포]\n- a\n\n[매니지마이헬스 배후 용의자 검거]\n- b\n\n[현대카드 80만건 유출]\n- c\n\n[쿠팡 80만건 유출]\n- d"
out, dropped = d.drop_same_day_dups(t, dup, {"[관리헬스 공격 용의자 체포]": "ManageMyHealth", "[매니지마이헬스 배후 용의자 검거]": "Manage My Health"})
assert dropped == ["[대한민국 출입국 웹사이트 침해]", "[매니지마이헬스 배후 용의자 검거]"], dropped
d._prev_cache[t["key"]] = [{"summary_ko": "[CJ올리브영 업무시스템 비인가 접근]\n고객 234만4549명, 6만1789건이 유출됐다."}]
out, dropped = d.drop_previous_events(t, "[유통업계 잇따른 유출]\n- 234만4549명과 6만1789건이다.")
assert len(dropped) == 1, out
d._prev_cache.clear()
print("OK8")
