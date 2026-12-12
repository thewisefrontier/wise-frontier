"""2026-12-12 기업분석 339759(Mastercard)·337134(Anthropic)·다이제스트: 1조 이상이 "410000억 달러"로 발행 — 병기값 자체가 틀려 모델이 그대로 베낌."""
from style_guard import to_won_style_amount as f
assert f(4.1e13) == "41조", f(4.1e13)
assert f(1.06e13) == "10조6000억"
assert f(1_250_000_000_000) == "1조2500억"
assert f(1_000_000_000_001) == "1조1"
assert f(912_5649_5759) == "912억5649만5759"   # 종전 동작 유지
assert f(30_000_000) == "3000만" and f(0) == "0"
import ai_digest as d
assert "[41조 달러]" in d.annotate_money("$41 trillion")
import company_analysis_writer as w
t, b, n, dropped = w.guard("[기업 분석] A", "[재무]\n- 결제액은 41조 달러였다.\n- 다른 값은 410000억 달러이다.", "gross volume of $41 trillion")
assert "41조 달러" in b and "410000억" not in b and dropped, (b, dropped)
print("ok")
