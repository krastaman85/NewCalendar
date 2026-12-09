"""Collaudo di tools/backup_sql.py con dati INVENTATI (nessun dato reale, nessuna rete).
Uso: python3 tests/collaudo_backup.py"""
import copy, importlib.util, json, os, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("backup_sql", os.path.join(ROOT, "tools", "backup_sql.py"))
bs = importlib.util.module_from_spec(spec); spec.loader.exec_module(bs)

res = []
def ck(n, c, x=""):
    res.append(bool(c)); print(("OK   " if c else "FAIL ") + n + ("" if c else f" -- {x}"), flush=True)

U = "11111111-2222-3333-4444-555555555555"
BASE = {
    "creato_il": "2026-12-01", "progetto": "diritti-visita (prova)", "mese_di_riferimento": "2026-11",
    "nota": "share_links esportati senza la colonna token",
    "conteggi": {"visits": 3, "day_notes": 1, "app_settings": 1, "visits_audit": 1, "share_links": 0},
    "app_settings": [{"user_id": U, "profile": {"richiedente": "Test O'Brien"}, "children": ["Figlio D'Angelo", "Altro"], "birthdates": {}, "schedule": {"ref": "2026-11-16"}, "updated_at": "2026-11-01T00:00:00Z"}],
    "visits": [{"user_id": U, "child": "Figlio D'Angelo", "day": "2026-11-04", "kind": "pern", "updated_at": "x"},
               {"user_id": U, "child": "Figlio D'Angelo", "day": "2026-11-05", "kind": "sing", "updated_at": "x"},
               {"user_id": U, "child": "Altro", "day": "2026-11-04", "kind": "pern", "updated_at": "x"}],
    "day_notes": [{"user_id": U, "day": "2026-11-25", "note": "Nota con apice d'uso e \"virgolette\"", "updated_at": "x"}],
    "visits_audit": [{"id": 1, "user_id": U, "child": "Altro", "day": "2026-11-04", "entity": "visita", "old_kind": None, "new_kind": "pern", "old_note": None, "new_note": None, "actor": "app", "changed_at": "x"}],
    "share_links": [],
}
def mod(f):
    d = copy.deepcopy(BASE); f(d); return d

err, riep = bs.verifica(BASE)
ck("backup valido accettato", not err, err)
ck("riepilogo: solo conteggi, nessun nome", riep["visits"] == 3 and riep["figli"] == 2 and "D'Angelo" not in json.dumps(riep) and riep["primo_giorno"] == "2026-11-04", riep)
ck("conteggio dichiarato diverso: respinto", bs.verifica(mod(lambda d: d["visits"].pop()))[0])
ck("tipo di visita non valido: respinto", bs.verifica(mod(lambda d: d["visits"][0].update(kind="altro")))[0])
ck("data non valida: respinta", bs.verifica(mod(lambda d: d["visits"][0].update(day="04.11.2026")))[0])
ck("duplicato (figlio, giorno): respinto", bs.verifica(mod(lambda d: (d["visits"].append(dict(d["visits"][0])), d["conteggi"].update(visits=4))))[0])
ck("due proprietari: respinto", bs.verifica(mod(lambda d: d["visits"][0].update(user_id="99999999-2222-3333-4444-555555555555")))[0])
ck("nota troppo lunga: respinta", bs.verifica(mod(lambda d: d["day_notes"][0].update(note="x" * 501)))[0])
ck("campo mancante: respinto", bs.verifica({k: v for k, v in BASE.items() if k != "visits"})[0])

prova = bs.genera_sql(BASE, False)
ck("SQL di prova finisce con rollback e non con commit", "\nrollback;" in prova and "\ncommit;" not in prova)
ck("SQL salvataggio finisce con commit", "\ncommit;" in bs.genera_sql(BASE, True) and "\nrollback;" not in bs.genera_sql(BASE, True))
ck("apici raddoppiati (nessuna iniezione dal contenuto)", "'Figlio D''Angelo'" in prova and "d''uso" in prova and "O''Brien" in prova)
ck("solo insert/upsert, nessuna cancellazione", "delete" not in prova.lower() and "truncate" not in prova.lower() and "drop table" not in prova.lower() and "update public" not in prova.lower())
ck("non ripristina storico né link", "insert into public.visits_audit" not in prova and "insert into public.share_links" not in prova)
ck("proprietario preso dal database, non dal file", U not in prova and "from auth.users" in prova)
ck("upsert sulle chiavi giuste", "on conflict (user_id, child, day)" in prova and "on conflict (user_id, day)" in prova and "on conflict (user_id) do update" in prova)

grande = mod(lambda d: (d.update(visits=[{"user_id": U, "child": "A", "day": "2026-%02d-%02d" % (1 + i // 28 % 12, 1 + i % 28), "kind": "pern"} for i in range(1100)]),
                         d["conteggi"].update(visits=1100)))
# 1100 giorni distinti non esistono in un anno: li rendo unici cambiando figlio
for i, r in enumerate(grande["visits"]): r["child"] = "F%d" % (i // 300)
e2, _ = bs.verifica(grande)
ck("backup grande valido", not e2, e2)
ck("INSERT a blocchi da 500 righe", bs.genera_sql(grande, False).count("insert into public.visits") == 3)

with tempfile.TemporaryDirectory() as t:
    f = os.path.join(t, "b.json"); json.dump(BASE, open(f, "w", encoding="utf-8"), ensure_ascii=False)
    o = os.path.join(t, "r.sql")
    ck("riga di comando: verifica e scrittura del file", bs.main([f, "--sql", "--out", o]) == 0 and "begin;" in open(o, encoding="utf-8").read())
    bad = json.loads(json.dumps(BASE)); bad["conteggi"]["visits"] = 99; json.dump(bad, open(f, "w", encoding="utf-8"))
    ck("riga di comando: backup non valido → esito 1, nessun SQL", bs.main([f, "--sql", "--out", o + "2"]) == 1 and not os.path.exists(o + "2"))
    open(f, "w").write("{non json")
    ck("riga di comando: file illeggibile → esito 1", bs.main([f]) == 1)

print(f"\n{sum(res)}/{len(res)} controlli superati")
sys.exit(0 if res and all(res) else 1)
