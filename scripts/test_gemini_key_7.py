"""2026-12-11 키 7개 확장 회귀: 모든 스크립트·워크플로우가 GEMINI_API_KEY_7까지 넘기는지."""
import glob
bad = []
for f in glob.glob("scripts/*.py") + glob.glob(".github/workflows/*.yml") + ["docs/weather.yml"]:
    if f.replace("\\", "/").split("/")[-1].startswith("test_"):
        continue
    s = open(f, encoding="utf-8").read()
    if s.count("GEMINI_API_KEY_6") > s.count("GEMINI_API_KEY_7"):
        bad.append(f)
assert not bad, bad
print("ok")
