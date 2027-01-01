from style_guard import josa_euro as e, josa_eul as u
assert e("신정") == "으로" and e("크리스마스") == "로" and e("설날") == "로" and e("신정(元日)") == "으로"
assert u("신정") == "을" and u("크리스마스") == "를" and u("어린이날") == "을"
print("ok josa")
