import concept_dict as c
cases = {
 "Rolex, dernière victime d'une vague de vol de données": "hacking",
 "Fnac Darty visé par une cyberattaque": "hacking",
 "Soudan : des dizaines de morts": "death",
 "Ola de ciberataques en España": "hacking",
 "Cessez-le-feu à Gaza": "ceasefire",
 "俄罗斯与乌克兰停火谈判": "ceasefire",
 "Zölle auf Stahl: Sanktionen drohen": "tariff_sanction",
}
for t, k in cases.items():
    assert k in c.concepts(t), (t, c.concepts(t))
assert not c.concepts("TIR 2026 : Sidwaya surclasse la RTB"), c.concepts("TIR 2026 : Sidwaya surclasse la RTB")
assert "hacking" not in c.concepts("Hackathon winners announced")
assert not c.concepts("Solidarity wins")
print("concept_dict ok")
