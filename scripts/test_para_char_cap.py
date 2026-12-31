import style_guard as g
long = ("근로장려금은 2027년 1월 1일 이후 발생한 소득에 대해 신청하는 것부터 소득요건과 지급액이 오른다. "
        "총소득 기준은 단독가구 2200만원에서 2600만원, 홑벌이가구 3200만원에서 3700만원이 된다. "
        "최대 지급액은 단독가구 165만원에서 180만원, 홑벌이가구 285만원에서 310만원으로 오른다.")
long = long + " " + long
out = g.cap_paragraph_chars(long)
assert all(len(p) <= g.MAX_PARA_CHARS for p in out.split("\n\n")) and "\n\n" in out
s = "[소제목]\n긴 문장입니다. " * 30
assert g.cap_paragraph_chars(s) == s                      # 줄바꿈 섞인 구조 블록은 그대로
assert g.cap_paragraph_chars("짧은 문단입니다.\n\n둘째입니다.") == "짧은 문단입니다.\n\n둘째입니다."
assert g.cap_paragraph_chars("A" * 400 + ".") == "A" * 400 + "."  # 한글 아니면 그대로
print("ok para char cap")
