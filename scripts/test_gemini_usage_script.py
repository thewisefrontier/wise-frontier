"""소비처 추적(2026-12-20): 사용량 버퍼 키에 스크립트 이름이 들어가고 rows에 script가 실리는지."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
import gemini_client as g
g._usage_buf.clear()
g._USAGE_SUPABASE_URL = "x"; g._USAGE_SUPABASE_KEY = "x"
g._log_usage("gemini-3.5-flash-lite", 1, "success", 1, 2, 3)
((d, m, k, sc), c), = g._usage_buf.items()
assert sc == g._SCRIPT_NAME and c["success"] == 1 and c["total"] == 3
print("ok")
