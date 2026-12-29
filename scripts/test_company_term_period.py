# 2026-12-29 349561(AMC): current ratio를 당좌비율로, 12개월 매출을 "3분기 기준 매출"로 쓴 사례
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import company_analysis_writer as w
mat = "AMC has a current ratio of 0.4x. For the 12 months ended Sept. 30, 2026, revenue reached $5.6 billion."
body = "[최근 실적]\n- 2026년 9월 30일로 끝난 12개월 동안 매출은 56억 달러\n[재무]\n- 당좌비율은 0.4배이다."
t, b = w.fix_term_period("[기업 분석] AMC, 2026년 3분기 기준 매출 56억 달러", body, mat)
assert "유동비율은 0.4배" in b and "최근 12개월 매출 56억" in t, (t, b)
# quick ratio가 원문에 함께 있으면 건드리지 않음
t2, b2 = w.fix_term_period("[기업 분석] X", "- 당좌비율 1.0배", mat + " quick ratio 0.9")
assert "당좌비율" in b2
print("ok")
