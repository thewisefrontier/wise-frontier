#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
관리자(TELEGRAM_ADMIN_CHAT_ID) ↔ 텔레그램 피드백 채널.

외출 중에도 텔레그램으로 보낸 피드백을 클라우드 예약 작업(claude.ai routine)이
읽어 코드를 고치고 PR을 열 수 있도록, getUpdates 폴링+ack과 답장 전송만 담당한다.
실제 코드 수정·PR 생성·승인은 호출하는 쪽(클로드)의 몫 — 이 스크립트는 메시지
입출력만.

사용:
    python scripts/telegram_feedback.py --token <TOKEN> --chat-id <CHAT_ID> check
    python scripts/telegram_feedback.py --token <TOKEN> --chat-id <CHAT_ID> reply "텍스트"
    python scripts/telegram_feedback.py --selftest   (네트워크 없이 필터링 로직만 검증)
"""
import argparse
import sys

import requests


def _api(token: str, method: str, **params):
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}", data=params, timeout=15)
    r.raise_for_status()
    return r.json()


def extract_feedback(updates: list, chat_id: str) -> list:
    """관리자 chat_id가 보낸 텍스트 메시지만 추려낸다. (selftest에서 네트워크 없이 검증)"""
    return [
        u["message"]["text"]
        for u in updates
        if "message" in u
        and "text" in u["message"]
        and str(u["message"].get("chat", {}).get("id")) == str(chat_id)
    ]


def check(token: str, chat_id: str) -> list:
    updates = _api(token, "getUpdates", timeout=0).get("result", [])
    feedback = extract_feedback(updates, chat_id)
    if updates:
        # offset 확인 호출 자체가 텔레그램 서버에 "다음부터는 이 뒤부터" 를 박아준다.
        # 로컬에 ack 상태를 따로 저장할 필요가 없음 — 다음 실행(새 프로세스)도 안 겹침.
        _api(token, "getUpdates", offset=updates[-1]["update_id"] + 1, timeout=0)
    return feedback


def reply(token: str, chat_id: str, text: str):
    _api(token, "sendMessage", chat_id=chat_id, text=text)


def _selftest():
    updates = [
        {"update_id": 10, "message": {"chat": {"id": 282422695}, "text": "기사 날짜 틀림"}},
        {"update_id": 11, "message": {"chat": {"id": 999999999}, "text": "모르는 사람이 보낸 메시지"}},
        {"update_id": 12, "message": {"chat": {"id": 282422695}, "sticker": {}}},  # 텍스트 없음
        {"update_id": 13, "channel_post": {"chat": {"id": 282422695}, "text": "채널 글"}},  # message 아님
    ]
    got = extract_feedback(updates, "282422695")
    assert got == ["기사 날짜 틀림"], got
    assert extract_feedback([], "282422695") == []
    print("selftest ok")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--token")
    p.add_argument("--chat-id")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("check")
    reply_p = sub.add_parser("reply")
    reply_p.add_argument("text")
    args = p.parse_args()

    if args.selftest:
        _selftest()
        return

    if not args.token or not args.chat_id or not args.cmd:
        p.error("--token/--chat-id 와 check|reply 가 필요합니다 (네트워크 없이 로직만 보려면 --selftest)")

    if args.cmd == "check":
        feedback = check(args.token, args.chat_id)
        if not feedback:
            print("NONE")
        else:
            for msg in feedback:
                print("---FEEDBACK---")
                print(msg)
    else:
        reply(args.token, args.chat_id, args.text)


if __name__ == "__main__":
    sys.exit(main())
