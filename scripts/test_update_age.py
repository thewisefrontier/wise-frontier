from datetime import datetime
from article_store import older_than_hours

now = datetime(2026, 12, 23, 14, 3)
assert older_than_hours("2026-12-20 12:34:00", 48, now)          # 12/20 기사(#345329) → 갱신 금지
assert older_than_hours("2026-12-20T12:34:00", 48, now)
assert not older_than_hours("2026-12-22 14:10", 48, now)         # 하루 전 → 허용
assert not older_than_hours("2026-12-21 14:04", 48, now)         # 47시간 59분 → 허용
assert older_than_hours("2026-12-21 14:03", 48, now)             # 정확히 48시간 → 금지
assert not older_than_hours(None, 48, now) and not older_than_hours("garbage", 48, now)  # 모르면 막지 않음
print("update_age ok")
