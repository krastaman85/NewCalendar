"""Verifica che il database NON sia raggiungibile da un client anonimo.

Usa soltanto la chiave PUBBLICA (publishable) già presente in cloud-config.js:
nessun segreto, nessun account, nessuna scrittura. Non stampa mai il contenuto
di una riga: solo codici di risposta e conteggi.

Cosa controlla (tutto come client anonimo):
  1. lettura e scrittura negate su visits, day_notes, app_settings, job_offers,
     agent_requests, visit_forms e sulle tabelle collegate (visits_audit,
     share_links, job_events, agent_log, import_keys);
  2. funzioni interne non richiamabili; link di condivisione inventato o
     malformato rifiutato, senza restituire dati;
  3. bucket privato `moduli`: nessun file pubblico, nessun elenco;
  4. la chiave nel repository è davvero quella pubblica e nel repository non
     c'è nessuna chiave segreta (sb_secret_…, JWT service_role).

NON può controllare da qui la scadenza e la revoca dei link (servirebbe un
link valido, e crearlo richiede l'account del proprietario): lo fa
supabase/verifica_rls.sql, in sola verifica con rollback.

Uso:  python3 tests/verifica_rls.py
Esito: 0 = tutto in regola, 1 = almeno un controllo fallito, 2 = database non raggiungibile.
"""
import base64, json, os, re, subprocess, sys, time
import urllib.error, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = open(os.path.join(ROOT, "cloud-config.js"), encoding="utf-8").read()
URL = re.search(r'url:\s*"([^"]+)"', CFG).group(1).rstrip("/")
KEY = re.search(r'key:\s*"([^"]+)"', CFG).group(1)

# Le sei tabelle richieste dal piano + quelle collegate che contengono dati sensibili.
RICHIESTE = ["visits", "day_notes", "app_settings", "job_offers", "agent_requests", "visit_forms"]
COLLEGATE = ["visits_audit", "share_links", "job_events", "agent_log", "import_keys"]
SENZA_USER_ID = {"import_keys"}   # la colonna user_id non esiste: niente prova di scrittura
ZERO = "00000000-0000-0000-0000-000000000000"

res = []          # (nome, esito) con esito in "OK" | "AVVISO" | "FAIL"
unreachable = False


def esito(nome, stato, dettaglio=""):
    res.append((nome, stato))
    print(f"{stato:<6} {nome}" + (f" -- {dettaglio}" if dettaglio and stato != "OK" else ""), flush=True)


def call(method, path, body=None, extra=None, retries=3):
    """Ritorna (http_status, testo). Ritenta solo sugli errori di rete."""
    global unreachable
    headers = {"apikey": KEY, "Content-Type": "application/json"}
    headers.update(extra or {})
    data = None if body is None else json.dumps(body).encode()
    for tentativo in range(retries):
        req = urllib.request.Request(URL + path, method=method, headers=headers, data=data)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except Exception as e:  # rete assente, DNS, timeout
            if tentativo == retries - 1:
                unreachable = True
                return 0, str(e)
            time.sleep(2 * (tentativo + 1))


def codice(testo):
    try:
        return json.loads(testo).get("code")
    except Exception:
        return None


# ── 1) tabelle: lettura e scrittura negate ─────────────────────────────────
for tabella in RICHIESTE + COLLEGATE:
    st, tx = call("GET", f"/rest/v1/{tabella}?select=*&limit=1")
    if st in (401, 403):
        esito(f"anonimo non legge {tabella}", "OK")
    elif st == 200 and tx.strip() == "[]":
        # il privilegio SELECT è concesso e solo la RLS nasconde le righe: regge, ma è
        # una difesa in meno rispetto al progetto (privilegi tolti ad anon).
        esito(f"anonimo non legge {tabella}", "AVVISO", "privilegio SELECT concesso ad anon; risposta vuota grazie alla RLS")
    elif st == 200:
        esito(f"anonimo non legge {tabella}", "FAIL", f"RIGHE VISIBILI ({len(json.loads(tx))} nella risposta)")
    elif st == 0:
        esito(f"anonimo non legge {tabella}", "FAIL", "database non raggiungibile: " + tx[:80])
    else:
        esito(f"anonimo non legge {tabella}", "FAIL", f"risposta inattesa HTTP {st} {codice(tx)}")
    if tabella in SENZA_USER_ID:
        continue
    # Scrittura: una DELETE con filtro impossibile non può toccare nessuna riga, qualunque sia l'esito.
    st, tx = call("DELETE", f"/rest/v1/{tabella}?user_id=eq.{ZERO}")
    if st in (401, 403):
        esito(f"anonimo non scrive su {tabella}", "OK")
    elif st in (200, 204):
        esito(f"anonimo non scrive su {tabella}", "AVVISO", "privilegio DELETE concesso ad anon; nessuna riga toccata (RLS)")
    elif st == 0:
        esito(f"anonimo non scrive su {tabella}", "FAIL", "database non raggiungibile: " + tx[:80])
    else:
        esito(f"anonimo non scrive su {tabella}", "FAIL", f"risposta inattesa HTTP {st} {codice(tx)}")

# ── 2) funzioni e link di condivisione ─────────────────────────────────────
st, tx = call("POST", "/rest/v1/rpc/ping", {})
esito("ping() risponde e non restituisce dati (solo l'ora)", "OK" if st == 200 and re.fullmatch(r'"\d{4}-\d{2}-\d{2}T[^"]+"', tx.strip()) else "FAIL", f"HTTP {st}")

for funzione in ("log_visit_change", "touch_updated_at", "block_extra_signups", "job_offers_touch", "job_offers_created"):
    st, tx = call("POST", f"/rest/v1/rpc/{funzione}", {})
    esito(f"funzione interna {funzione}() non richiamabile", "OK" if st in (401, 403, 404) else "FAIL", f"HTTP {st} {codice(tx)}")

st, tx = call("POST", "/rest/v1/rpc/get_shared_calendar", {"p_token": "11111111-2222-4333-8444-555555555555"})
esito("link inventato rifiutato (28000) e senza dati", "OK" if st == 403 and codice(tx) == "28000" and "visits" not in tx else "FAIL", f"HTTP {st} {codice(tx)}")
st, tx = call("POST", "/rest/v1/rpc/get_shared_calendar", {"p_token": "non-un-uuid"})
esito("token malformato rifiutato", "OK" if st == 400 and "visits" not in tx else "FAIL", f"HTTP {st} {codice(tx)}")
st, tx = call("POST", "/rest/v1/rpc/get_shared_calendar", {})
esito("link senza token rifiutato", "OK" if st in (400, 404) and "visits" not in tx else "FAIL", f"HTTP {st} {codice(tx)}")

# ── 3) archivio moduli: bucket privato ─────────────────────────────────────
st, tx = call("GET", "/storage/v1/object/public/moduli/prova/prova.jpg")
esito("bucket «moduli» non pubblico", "OK" if st in (400, 401, 403, 404) else "FAIL", f"HTTP {st}")
st, tx = call("POST", "/storage/v1/object/list/moduli", {"prefix": "", "limit": 1})
try:
    vuoto = st == 200 and json.loads(tx) == []
except Exception:
    vuoto = False
esito("bucket «moduli»: nessun elenco per anonimo", "OK" if vuoto or st in (400, 401, 403, 404) else "FAIL", f"HTTP {st}")

# ── 4) chiavi: quella nel repository è pubblica, nessuna segreta ───────────
def jwt_ruolo(token):
    try:
        p = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).get("role")
    except Exception:
        return None

esito("cloud-config.js contiene la chiave pubblica", "OK" if KEY.startswith("sb_publishable_") or jwt_ruolo(KEY) == "anon" else "FAIL", "la chiave non è «sb_publishable_…» né un JWT con ruolo anon")

def file_del_repo():
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
        return [f for f in out.decode("utf-8").split("\0") if f]
    except Exception:
        found = []
        for d, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in (".git", "node_modules")]
            found += [os.path.relpath(os.path.join(d, f), ROOT) for f in files]
        return found

SEGRETO = re.compile(r"sb_secret_[A-Za-z0-9_\-]{16,}")
JWT = re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")
trovati = []
for rel in file_del_repo():
    if rel.lower().endswith((".png", ".pdf", ".ico", ".jpg", ".jpeg", ".woff", ".woff2", ".pyc", ".lock")):
        continue
    try:
        testo = open(os.path.join(ROOT, rel), encoding="utf-8", errors="ignore").read()
    except OSError:
        continue
    if SEGRETO.search(testo):
        trovati.append(rel + " (sb_secret_…)")
    for m in JWT.findall(testo):
        if jwt_ruolo(m) in ("service_role", "supabase_admin", "postgres"):
            trovati.append(rel + f" (JWT con ruolo {jwt_ruolo(m)})")
esito("nessuna chiave segreta Supabase nel repository", "OK" if not trovati else "FAIL", "; ".join(trovati))

# ── riepilogo ──────────────────────────────────────────────────────────────
fail = [n for n, s in res if s == "FAIL"]
avvisi = [n for n, s in res if s == "AVVISO"]
print(f"\n{sum(1 for _, s in res if s == 'OK')} ok, {len(avvisi)} avvisi, {len(fail)} falliti su {len(res)} controlli")
print("Scadenza e revoca dei link di condivisione: vedi supabase/verifica_rls.sql (richiede l'amministrazione SQL).")
if unreachable:
    print("Database non raggiungibile da questa rete: verifica NON conclusiva.")
    sys.exit(2)
sys.exit(1 if fail else 0)
