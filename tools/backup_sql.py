"""Verifica un backup mensile (NewCalendar_backup_AAAA-MM.json) e, se richiesto, ne ricava
lo SQL di ripristino. Lavora SOLO in locale: nessuna rete, nessuna chiave, niente viene
inviato o eseguito. Non stampa mai nomi, note o date dei figli: solo conteggi.

Uso:
  python3 tools/backup_sql.py BACKUP.json                      # solo verifica
  python3 tools/backup_sql.py BACKUP.json --sql --out R.sql    # SQL di PROVA (finisce con rollback)
  python3 tools/backup_sql.py BACKUP.json --sql --commit --out R.sql   # SQL che salva (commit)

Cosa ripristina: visits, day_notes, app_settings (inserisce o aggiorna; NON cancella nulla).
Cosa NON ripristina: visits_audit (lo storico lo scrive solo il database: i nuovi inserimenti
generano nuove righe «amministrazione SQL») e share_links (nel backup manca il token: i link
vanno ricreati dall'app). Vedi docs/ripristino-backup.md.

Il file SQL generato contiene dati di minori: tienilo fuori da git (è già in .gitignore),
non condividerlo e cancellalo dopo l'uso.
Esito: 0 = backup valido, 1 = backup non valido.
"""
import argparse, json, re, sys

TABELLE = ("visits", "day_notes", "app_settings", "visits_audit", "share_links")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
BLOCCO = 500   # righe per INSERT


def verifica(d):
    """Ritorna (errori, riepilogo). Solo conteggi nel riepilogo."""
    err = []
    if not isinstance(d, dict):
        return ["il file non è un oggetto JSON"], {}
    for k in TABELLE + ("conteggi", "creato_il", "progetto", "mese_di_riferimento"):
        if k not in d:
            err.append(f"manca il campo «{k}»")
    if err:
        return err, {}
    for k in TABELLE:
        if not isinstance(d[k], list):
            err.append(f"«{k}» non è un elenco")
        elif d["conteggi"].get(k) != len(d[k]):
            err.append(f"«{k}»: conteggio dichiarato {d['conteggi'].get(k)} ≠ righe presenti {len(d[k])} (file troncato o modificato?)")
    if err:
        return err, {}
    if not re.fullmatch(r"\d{4}-\d{2}", str(d["mese_di_riferimento"])):
        err.append("«mese_di_riferimento» non è AAAA-MM")
    utenti = {r.get("user_id") for k in ("visits", "day_notes", "app_settings") for r in d[k]}
    if len(utenti) > 1:
        err.append(f"più di un user_id nel backup ({len(utenti)}): il database ha un solo proprietario")
    visti = set()
    for r in d["visits"]:
        if r.get("kind") not in ("pern", "sing"):
            err.append("visits: tipo non valido (ammessi pern, sing)"); break
        if not DAY.match(str(r.get("day", ""))):
            err.append("visits: data non valida"); break
        if not (isinstance(r.get("child"), str) and 1 <= len(r["child"]) <= 60):
            err.append("visits: nome del figlio assente o troppo lungo"); break
        if (r["child"], r["day"]) in visti:
            err.append("visits: coppia (figlio, giorno) duplicata"); break
        visti.add((r["child"], r["day"]))
    for r in d["day_notes"]:
        if not DAY.match(str(r.get("day", ""))) or not isinstance(r.get("note"), str) or not (1 <= len(r["note"]) <= 500):
            err.append("day_notes: giorno o nota non validi (nota 1-500 caratteri)"); break
    if len(d["app_settings"]) > 1:
        err.append("app_settings: più di una riga")
    for r in d["app_settings"]:
        if not isinstance(r.get("children"), list) or not isinstance(r.get("profile"), dict):
            err.append("app_settings: «children» o «profile» non validi"); break
    giorni = sorted(r["day"] for r in d["visits"] if isinstance(r.get("day"), str))
    riep = {"mese_di_riferimento": d["mese_di_riferimento"], "creato_il": d["creato_il"],
            **{k: len(d[k]) for k in TABELLE}, "figli": len({r["child"] for r in d["visits"] if isinstance(r.get("child"), str)}),
            "primo_giorno": giorni[0] if giorni else None, "ultimo_giorno": giorni[-1] if giorni else None}
    return err, riep


def lit(v):
    """Letterale SQL di testo (apici raddoppiati; nessun byte nullo)."""
    return "NULL" if v is None else "'" + str(v).replace("\x00", "").replace("'", "''") + "'"


def jlit(v):
    return lit(json.dumps(v, ensure_ascii=False)) + "::jsonb"


def blocchi(righe):
    for i in range(0, len(righe), BLOCCO):
        yield righe[i:i + BLOCCO]


def genera_sql(d, commit):
    o = ["-- Ripristino da backup " + str(d["mese_di_riferimento"]) + " (creato il " + str(d["creato_il"]) + ")",
         "-- CONTIENE DATI DI MINORI: non condividere, non mettere in git, cancellare dopo l'uso.",
         "-- Inserisce o aggiorna; non cancella nulla. visits_audit e share_links non vengono ripristinati.",
         "begin;",
         "create temp table _proprietario on commit drop as select id from auth.users order by created_at limit 1;",
         "do $$ begin if (select count(*) from _proprietario) <> 1 then raise exception 'Nessun proprietario in auth.users: il ripristino richiede l''account esistente'; end if; end $$;"]
    for b in blocchi(sorted(d["visits"], key=lambda r: (r["day"], r["child"]))):
        vals = ",\n  ".join(f"({lit(r['child'])}, {lit(r['day'])}::date, {lit(r['kind'])})" for r in b)
        o.append("insert into public.visits (user_id, child, day, kind)\nselect (select id from _proprietario), v.child, v.day, v.kind from (values\n  " + vals +
                 "\n) as v(child, day, kind)\non conflict (user_id, child, day) do update set kind = excluded.kind where public.visits.kind is distinct from excluded.kind;")
    for b in blocchi(sorted(d["day_notes"], key=lambda r: r["day"])):
        vals = ",\n  ".join(f"({lit(r['day'])}::date, {lit(r['note'])})" for r in b)
        o.append("insert into public.day_notes (user_id, day, note)\nselect (select id from _proprietario), v.day, v.note from (values\n  " + vals +
                 "\n) as v(day, note)\non conflict (user_id, day) do update set note = excluded.note where public.day_notes.note is distinct from excluded.note;")
    for r in d["app_settings"]:
        o.append("insert into public.app_settings (user_id, profile, children, birthdates, schedule)\nselect id, " +
                 f"{jlit(r.get('profile', {}))}, {jlit(r.get('children', []))}, {jlit(r.get('birthdates', {}))}, {jlit(r.get('schedule', {}))} from _proprietario\n"
                 "on conflict (user_id) do update set profile = excluded.profile, children = excluded.children, birthdates = excluded.birthdates, schedule = excluded.schedule;")
    o.append("-- Controllo: i conteggi qui sotto devono essere almeno pari a quelli del backup (il database può avere più righe).")
    o.append(f"select (select count(*) from public.visits) as visits, {len(d['visits'])} as visits_nel_backup, "
             f"(select count(*) from public.day_notes) as day_notes, {len(d['day_notes'])} as day_notes_nel_backup;")
    o.append("commit;" if commit else "rollback;  -- PROVA: nessuna modifica salvata. Rigenera con --commit per salvare.")
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("backup")
    ap.add_argument("--sql", action="store_true", help="genera lo SQL di ripristino")
    ap.add_argument("--commit", action="store_true", help="con --sql: finisce con commit invece di rollback")
    ap.add_argument("--out", help="file di uscita (UTF-8); senza, stampa a video")
    a = ap.parse_args(argv)
    try:
        d = json.load(open(a.backup, encoding="utf-8"))
    except Exception as e:
        print("Backup illeggibile:", type(e).__name__); return 1
    err, riep = verifica(d)
    for e in err:
        print("ERRORE:", e)
    if err:
        print("Backup NON valido: non usarlo per il ripristino."); return 1
    print("Backup valido.", json.dumps(riep, ensure_ascii=False))
    if a.sql:
        sql = genera_sql(d, a.commit)
        if a.out:
            open(a.out, "w", encoding="utf-8", newline="\n").write(sql)
            print(f"SQL scritto in {a.out} ({'COMMIT' if a.commit else 'PROVA con rollback'}). Contiene dati di minori: non condividerlo.")
        else:
            sys.stdout.buffer.write(sql.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
