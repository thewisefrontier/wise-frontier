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
