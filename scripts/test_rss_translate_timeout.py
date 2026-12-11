# 2026-12-11: rss_processor 번역 무한 대기·429 연타로 처리 단계가 매번 20분 타임아웃(큐 5만 건 적체) 회귀 테스트
import os, sys, time
os.environ["TRANSLATE_TIMEOUT"] = "0.3"; os.environ["TRANSLATE_BREAKER"] = "3"
sys.path.insert(0, os.path.dirname(__file__))
import rss_processor as rp

class Hang:
    def __init__(self, **k): pass
    def translate(self, t): time.sleep(5); return t
rp.GoogleTranslator = Hang
t = time.time()
for _ in range(3):
    try: rp.safe_translate("x"); assert False
    except Exception: pass
assert time.time() - t < 3, "시간 상한 없음"
t = time.time()
try: rp.safe_translate("x"); assert False
except RuntimeError as e: assert "breaker" in str(e)
assert time.time() - t < 0.1, "차단기가 즉시 던져야 함"
print("ok")
