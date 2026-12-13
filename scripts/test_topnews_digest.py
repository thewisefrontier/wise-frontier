"""오늘의 주요뉴스(topnews) 설정 검증 — 2026-12-05 신설. 실행: python scripts/test_topnews_digest.py"""
import ai_digest as a

t = a.TOPICS["topnews"]
assert a._matches(t, {"title_ko": "OECD, 한국 성장률 전망 상향", "title_en": ""})  # 키워드 없이 전부 통과
assert t["live_only"] and not t.get("hold") and t["live_feeds"]   # 12/13 hold 해제(사용자 승인) 이후 바로 공개
assert t["min_bullets"] == 2 and t["repost_days"] == 1
assert "topnews_digest_" in open(__import__("os").path.join(__import__("os").path.dirname(__file__), "auto_dedup.py"), encoding="utf8").read()
p = a.build_digest_prompt(t, [{"title_ko": "테스트", "title_en": "테스트", "full_text": "본문"}])
assert "8~12개" in p
print("ok")

# 2026-12-13: 제목에만 있고 본문 소제목엔 없는 소식은 제목에서 뺀다(실사례 12/9 340133, 12/10 340388).
assert t["strict_title"]
body = "[철도노조, 노사 합의로 총파업 유보]\n- 철도노조는 9일 총파업을 유보했다.\n\n[권경애 변호사 손해배상 판결 확정]\n- 대법원은 판결을 확정했다."
assert a.drop_unsupported_title_parts("[오늘의 주요뉴스] 철도 노사 합의로 총파업 유보 및 대법원장 탄핵소추안 본회의 보고", body) \
    == "[오늘의 주요뉴스] 철도 노사 합의로 총파업 유보"
body2 = body + "\n\n[조희대 대법원장 탄핵소추안 본회의 보고]\n- 국회는 9일 보고했다."
title2 = "[오늘의 주요뉴스] 철도 노사 합의로 총파업 유보 및 대법원장 탄핵소추안 본회의 보고"
assert a.drop_unsupported_title_parts(title2, body2) == title2  # 둘 다 본문에 있으면 그대로
assert a.drop_unsupported_title_parts("[오늘의 주요뉴스] 없는 소식 하나", body) == "[오늘의 주요뉴스] 철도노조, 노사 합의로 총파업 유보"
print("strict_title ok")

# 2026-12-13: 숫자 게이트 — 근거 원문에 같은 값이 없는 숫자 불릿은 지운다(12/8 339758 아우디 42억 달러 → 원문 40억).
assert t["number_guard"]
assert a._num_value("16만2천") == a._num_value("16만2000") == a._num_value("162,000") == 162000
assert a._num_value("1억5500만") == 155000000 and a._num_value("4.25") == 4.25
assert a._num_values("12월 13일 오전 9시 2026년 3명 57만명 24.5%") == {570000, 24.5}  # 날짜·시각·연도·10 미만 제외
cands = [{"title_ko": "아우디, 미국 공장에 40억달러 투자", "full_text": "아우디는 40억 달러를 투자해 연 21만대를 생산한다."}]
body = "[아우디, 미국 공장 투자]\n- 아우디는 42억 달러를 투자한다.\n- 연 21만 대를 생산한다."
out, dropped = a.strip_unsupported_numbers(body, {"[아우디, 미국 공장 투자]": [1]}, cands)
assert "42억" not in out and "21만" in out and len(dropped) == 1, (out, dropped)
out, dropped = a.strip_unsupported_numbers("[아우디 42억 달러 투자]\n- 투자한다.\n- 생산한다.", {"[아우디 42억 달러 투자]": [1]}, cands)
assert out.strip() == "" and len(dropped) == 3  # 소제목 숫자가 틀리면 소식 전체
print("number_guard ok")
