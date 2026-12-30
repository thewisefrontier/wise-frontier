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

# 모델이 단 원문 번호 검증(12/15 몬조에 ClickHouse, 12/16 클라우드플레어에 Anthropic)
cands = [
    {"title_en": "Monzo raises $60M led by D.E. Shaw", "full_text": "Monzo funding of $60 million 600000", "url": "u1"},
    {"title_en": "ClickHouse raises $500M Series E", "full_text": "ClickHouse $500 million valuation $25 billion", "url": "u2"},
]
raw = "[몬조, 투자 유치] (원문 2 · Monzo)\n- 6000만 달러를 유치했다.\n\n[클릭하우스 투자] (원문 2 · ClickHouse)\n- 5억 달러를 유치했다.\n\n[없는회사] (원문 1 · Zyxel)\n- 3억 달러.\n"
names = d.source_names(raw)
assert names == {"[몬조, 투자 유치]": "Monzo", "[클릭하우스 투자]": "ClickHouse", "[없는회사]": "Zyxel"}, names
body, tags = d.split_source_tags(raw)
assert "원문" not in body and tags["[몬조, 투자 유치]"] == [2]
body, tags, log = d.verify_source_tags(body, tags, names, cands)
assert tags["[몬조, 투자 유치]"] == [1], tags          # 이름으로 번호 보정
assert tags["[클릭하우스 투자]"] == [2]                  # 맞는 번호는 그대로
assert "[없는회사]" not in body and len(log) == 2, (body, log)  # 어느 원문에도 없으면 삭제
# 이름 없이 숫자만으로 보정
b2, t2, l2 = d.verify_source_tags("[X 투자]\n- 5억 달러, 250억 달러.", {"[X 투자]": [1]}, {}, cands)
assert t2["[X 투자]"] == [2], (t2, l2)
print("ok tags")

# 한국어 원문을 인용한 소제목은 영문 이름 대조로 지우지 않는다(2026-12-23 한국신용카드결제·2026-12-22 한화솔루션 등 삭제 사고)
kc = [{"title_en": "한국신용카드결제 정산 시스템 침해... 결제 관련 정보 등 유출", "full_text": "카드번호 유출", "url": "k1"}]
b3, t3, l3 = d.verify_source_tags("[한국신용카드결제 해킹]\n- 카드번호가 유출됐다.", {"[한국신용카드결제 해킹]": [1]},
                                  {"[한국신용카드결제 해킹]": "Korea Credit Card Settlement"}, kc)
assert "[한국신용카드결제 해킹]" in b3 and not l3, (b3, l3)
print("ok ko-source name")


def _test_same_day_dup():
    import ai_digest as d
    t = d.TOPICS["hacking"] if hasattr(d, "TOPICS") else {}
    body = ("[토스증권 사내 시스템 오류로 임직원 등 997명 개인정보 유출]\n가\n\n"
            "[토스증권 설문 공개 오류로 업무 대금 지급 대상자 명단 노출]\n나\n\n"
            "[GS25 교육 플랫폼 겟스마트 해킹으로 가맹점주 정보 유출]\n다")
    out, dr = d.drop_same_day_dups(t, body)
    assert len(dr) == 1 and "GS25" in out and "설문" not in out, dr
    assert "(원문 29일 발행)" not in d._BAD_SRC_TAG_RE.sub("", "[a] (원문 29일 발행)")
    print("ok same-day dup")


_test_same_day_dup()
