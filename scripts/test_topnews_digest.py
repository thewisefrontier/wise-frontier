"""오늘의 주요뉴스(topnews) 설정 검증 — 2026-12-05 신설. 실행: python scripts/test_topnews_digest.py"""
import ai_digest as a

t = a.TOPICS["topnews"]
assert a._matches(t, {"title_ko": "OECD, 한국 성장률 전망 상향", "title_en": ""})  # 키워드 없이 전부 통과
assert t["live_only"] and t["hold"] and t["live_feeds"]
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
