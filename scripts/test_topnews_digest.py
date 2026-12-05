"""오늘의 주요뉴스(topnews) 설정 검증 — 2026-12-05 신설. 실행: python scripts/test_topnews_digest.py"""
import ai_digest as a

t = a.TOPICS["topnews"]
assert a._matches(t, {"title_ko": "OECD, 한국 성장률 전망 상향", "title_en": ""})  # 키워드 없이 전부 통과
assert t["live_only"] and t["hold"] and t["live_feeds"]
assert "topnews_digest_" in open(__import__("os").path.join(__import__("os").path.dirname(__file__), "auto_dedup.py"), encoding="utf8").read()
p = a.build_digest_prompt(t, [{"title_ko": "테스트", "title_en": "테스트", "full_text": "본문"}])
assert "8~12개" in p
print("ok")
