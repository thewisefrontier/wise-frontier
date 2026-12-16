"""소식별 근거 분리: 12/16 343500(클라우드플레어에 Anthropic·UAE 출처)·12/15 343332(몬조에 ClickHouse) 회귀."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import ai_digest as d

ch = {"title_en": "ClickHouse raises $500M Series E at $25B valuation", "full_text": "ClickHouse raised $500 million.", "url": "https://a/1"}
same = {"title_en": "ClickHouse lands $500 million from Goldman", "full_text": "x", "url": "https://a/2"}
other = {"title_en": "All Purpose raises $180M for AI agent teams", "full_text": "$180M", "url": "https://a/3"}
ch["_members"] = [same, other]
assert d.real_members(ch) == [same]
c2 = [ch]
urls = [c["url"] for c in d._cited([1], c2)]
assert urls == ["https://a/1", "https://a/2"], urls
body = "[ClickHouse 투자]\n- 5억 달러를 유치했다.\n- 1억8000만 달러를 유치했다."
out, dropped = d.strip_unsupported_numbers(body, {"[ClickHouse 투자]": [1]}, c2)
assert dropped and "1억8000만" not in out, (out, dropped)
print("ok")
