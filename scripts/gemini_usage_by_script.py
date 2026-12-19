"""Actions 로그의 '[Gemini 사용 요약]' 줄을 모아 스크립트·워크플로별 flash-lite 호출을 집계(읽기 전용).
사용: python scripts/gemini_usage_by_script.py [시작_UTC=태평양 자정(KST 17시)]  예) 2026-12-19T08:00:00Z
gemini_usage_daily에 스크립트 열이 없어 소비처를 알 수 없던 문제(2026-12-19 사용자 지시) 대응. DB 스키마는 건드리지 않는다."""
import json, re, subprocess, sys, collections
from concurrent.futures import ThreadPoolExecutor
GH = r"C:\Program Files\GitHub CLI\gh.exe"
since = sys.argv[1] if len(sys.argv) > 1 else "2026-12-19T08:00:00Z"
def gh(*a):
    return subprocess.run([GH, *a], capture_output=True, text=True, encoding="utf-8", errors="ignore").stdout
runs = [r for r in json.loads(gh("run", "list", "--limit", "400", "--json", "databaseId,workflowName,createdAt")) if r["createdAt"] >= since]
def one(r):
    return r["workflowName"], gh("run", "view", str(r["databaseId"]), "--log")
tot = collections.defaultdict(lambda: [0, 0, 0])
with ThreadPoolExecutor(8) as ex:
    for wf, log in ex.map(one, runs):
        for m in re.finditer(r"\[Gemini 사용 요약\] (\S+) (.*)", log):
            for mm in re.finditer(r"([\w.\-]+)=(\d+)\(429:(\d+)\)", m.group(2)):
                if "lite" in mm.group(1):
                    t = tot[(wf, m.group(1))]; t[0] += int(mm.group(2)); t[1] += int(mm.group(3)); t[2] += 1
print(f"실행 {len(runs)}건 / flash-lite 성공 합계 {sum(v[0] for v in tot.values())}")
for k, v in sorted(tot.items(), key=lambda x: -x[1][0]):
    print(f"{v[0]:5d} (429:{v[1]:4d}, {v[2]}회) {k[0]} / {k[1]}")
