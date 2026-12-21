# 영화 345825 "46600만 달러" → "4억6600만 달러" (만 앞 다섯 자리 이상 회귀 테스트)
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from style_guard import strip_number_commas as f
assert f("흥행 46600만 달러") == "흥행 4억6600만 달러", f("흥행 46600만 달러")
assert f("3000만원·1508만 명") == "3000만원·1508만 명"
assert f("12,500명") == "1만2500명"
assert f("65048만명") == "6억5048만명"
print("bad man unit ok")
