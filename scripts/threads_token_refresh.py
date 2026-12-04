# -*- coding: utf-8 -*-
"""THREADS_TOKEN 갱신(60일 유효) — 로컬 PC에서만 실행(GitHub Actions는 자기 Secret을 못 고친다).
월 1회면 충분(만료 전이라도 갱신하면 그때부터 60일 다시 늘어남). 새 토큰을 로컬 .env와
GitHub Secret(gh CLI, 이미 로그인됨) 양쪽에 반영한다. 터미널에 토큰 값 자체는 찍지 않는다.
사용: python scripts/threads_token_refresh.py"""
import os, sys, json, urllib.request, urllib.parse, subprocess
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
ENV = os.path.join(REPO_ROOT, ".env")
REPO = "thewisefrontier/wise-frontier"

load_dotenv(ENV)
cur_tok = os.environ.get("THREADS_TOKEN")
if not cur_tok:
    sys.exit(f"{ENV} 에 THREADS_TOKEN 없음")

q = urllib.parse.urlencode(dict(grant_type="th_refresh_token", access_token=cur_tok))
new_tok = json.load(urllib.request.urlopen("https://graph.threads.net/refresh_access_token?" + q, timeout=30))["access_token"]

lines = [("THREADS_TOKEN=" + new_tok) if l.startswith("THREADS_TOKEN=") else l
         for l in open(ENV, encoding="utf-8-sig").read().splitlines()]
open(ENV, "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")

r = subprocess.run(["gh", "secret", "set", "THREADS_TOKEN", "--repo", REPO],
                    input=new_tok, text=True, capture_output=True)
if r.returncode != 0:
    sys.exit("gh secret set 실패: " + r.stderr[:300])
print("THREADS_TOKEN 갱신 완료 (.env + GitHub Secret)")
