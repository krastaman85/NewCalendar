"""Collaudo dell'app con un database simulato (nessun dato reale toccato).
Uso: python3 tests/collaudo_app_simulato.py"""
import json, re, sys, time, subprocess, os, base64, urllib.parse
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); URL = "http://localhost:8790/"
SB = "https://cbsqavoengtdloirtxxz.supabase.co"
UID = "11111111-2222-3333-4444-555555555555"; EMAIL = "prova@example.org"
res = []
def ck(n, c, x=""):
    res.append(c); print(("OK   " if c else "FAIL ") + n + ("" if c else f" -- {x}"), flush=True)

store = {"visits": {}, "notes": {}, "settings": None, "audit": [], "calls": []}
def b64(o): return base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")
TOKEN = b64({"alg":"HS256","typ":"JWT"}) + "." + b64({"sub":UID,"email":EMAIL,"exp":int(time.time())+7200,"role":"authenticated","aud":"authenticated"}) + ".firma"
USER = {"id": UID, "email": EMAIL, "aud": "authenticated", "role": "authenticated"}
SESSION = {"access_token": TOKEN, "token_type": "bearer", "expires_in": 7200, "expires_at": int(time.time())+7200, "refresh_token": "r1", "user": USER}
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*", "access-control-expose-headers": "*"}

def parse_in(v):  # in.(a,b)
    v = v[len("in.("):-1]; return [x.strip('"') for x in v.split(",")] if v else []

def handler(route):
    req = route.request; u = urllib.parse.urlparse(req.url); q = urllib.parse.parse_qs(u.query)
    if req.method == "OPTIONS": return route.fulfill(status=204, headers=CORS)
    store["calls"].append((req.method, u.path))
    J = lambda data, st=200: route.fulfill(status=st, headers={**CORS, "content-type": "application/json"}, body=json.dumps(data))
    p = u.path
    if p.startswith("/auth/v1/token"): return J(SESSION)
    if p == "/auth/v1/user":
        if req.method == "PUT": store["newpw"] = (req.post_data_json or {}).get("password"); return J(USER)
        return J(USER)
    if p == "/auth/v1/logout": return route.fulfill(status=204, headers=CORS)
    if p == "/auth/v1/recover": store["recover"] = True; return J({})
    if p == "/rest/v1/rpc/get_shared_calendar":
        vis = [{"child": c, "day": d, "kind": k} for (c, d), k in sorted(store["visits"].items(), key=lambda x: x[0][1])]
        notes = [{"day": d, "note": n} for d, n in sorted(store["notes"].items())]
        return J({"label": "Collaudo", "date_from": None, "date_to": None, "expires_at": "2026-12-31T00:00:00Z",
                  "children": (store["settings"] or {}).get("children", []), "visits": vis, "notes": notes, "generated_at": "2026-11-27T10:00:00Z"})
    if p.startswith("/storage/v1/object"):
        objs = store.setdefault("objects", {})
        if req.method == "POST" and "/object/moduli/" in p:
            objs[p.split("/object/moduli/", 1)[1]] = req.post_data_buffer; return J({"Key": "moduli/x"})
        if req.method == "DELETE":
            for name in (body or {}).get("prefixes", []): objs.pop(name, None)
            return J([{"name": n} for n in (body or {}).get("prefixes", [])])
        if req.method == "GET":
            store["downloads"] = store.get("downloads", 0) + 1
            png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")
            return route.fulfill(status=200, headers={**CORS, "content-type": "image/png"}, body=png)
    m = re.match(r"/rest/v1/(\w+)", p); table = m.group(1) if m else ""
    off = int(q.get("offset", ["0"])[0]); lim = int(q.get("limit", ["100000"])[0])
    accept = req.headers.get("accept", "")
    body = req.post_data_json if req.post_data else None
    if table == "visits":
        if req.method == "GET":
            rows = [{"child": c, "day": d, "kind": k} for (c, d), k in sorted(store["visits"].items(), key=lambda x: (x[0][1], x[0][0]))]
            return J(rows[off:off+lim])
        if req.method == "POST":
            for r in (body if isinstance(body, list) else [body]):
                old = store["visits"].get((r["child"], r["day"]))
                store["visits"][(r["child"], r["day"])] = r["kind"]
                if old != r["kind"]: store["audit"].append({"entity":"visita","child":r["child"],"day":r["day"],"old_kind":old,"new_kind":r["kind"],"changed_at":"2026-11-27T10:00:00Z","actor":EMAIL+" (app)"})
            return route.fulfill(status=201, headers=CORS)
        if req.method == "DELETE":
            child = q["child"][0][3:]; days = parse_in(q["day"][0])
            for d in days:
                old = store["visits"].pop((child, d), None)
                if old: store["audit"].append({"entity":"visita","child":child,"day":d,"old_kind":old,"new_kind":None,"changed_at":"2026-11-27T10:00:00Z","actor":EMAIL+" (app)"})
            return route.fulfill(status=204, headers=CORS)
    if table == "day_notes":
        if req.method == "GET": return J([{"day": d, "note": n} for d, n in sorted(store["notes"].items())][off:off+lim])
        if req.method == "POST":
            for r in (body if isinstance(body, list) else [body]): store["notes"][r["day"]] = r["note"]
            return route.fulfill(status=201, headers=CORS)
        if req.method == "DELETE":
            for d in parse_in(q["day"][0]): store["notes"].pop(d, None)
            return route.fulfill(status=204, headers=CORS)
    if table == "app_settings":
        if req.method == "GET":
            s = store["settings"]
            if "vnd.pgrst.object" in accept:
                if s: return J(s)
                return J({"code": "PGRST116", "details": "The result contains 0 rows", "hint": None, "message": "JSON object requested, multiple (or no) rows returned"}, 406)
            return J([s] if s else [])
        if req.method == "POST": store["settings"] = body if not isinstance(body, list) else body[0]; return route.fulfill(status=201, headers=CORS)
    if table == "visits_audit": return J(list(reversed(store["audit"]))[:100])
    if table == "share_links": return J([])
    if table == "agent_requests":
        if req.method == "GET":
            rows = store.setdefault("agent", [])
            store.setdefault("agent_gets", []).append({k: v[0] for k, v in q.items()})
            if q.get("status", [""])[0].startswith("eq."): rows = [r for r in rows if r["status"] == q["status"][0][3:]]
            if q.get("kind", [""])[0].startswith("neq."): rows = [r for r in rows if r["kind"] != q["kind"][0][4:]]
            return J(rows)
        if req.method == "PATCH":
            rid = int(q["id"][0][3:])
            for r in store.setdefault("agent", []):
                if r["id"] == rid: r.update(body)
            return route.fulfill(status=204, headers=CORS)
    if table == "job_offers":
        if req.method == "GET": return J(store.setdefault("jobs", []))
        if req.method == "PATCH":
            jid = q["id"][0][3:]
            allowed = {"status", "decision_reason", "sent_on", "response", "notes", "want_draft", "want_send", "want_send_at"}
            if set(body) - allowed: return J({"message": "colonna non permessa"}, 403)
            for r in store.setdefault("jobs", []):
                if r["id"] == jid: r.update(body)
            return route.fulfill(status=204, headers=CORS)
    if table == "visit_forms":
        fl = store.setdefault("forms", [])
        if req.method == "GET": return J(sorted(fl, key=lambda r: r["month"], reverse=True))
        if req.method == "POST":
            for r in (body if isinstance(body, list) else [body]): fl.append({**r, "id": "f%d" % (len(fl) + 1)})
            return route.fulfill(status=201, headers=CORS)
        if req.method == "PATCH":
            if set(body) - {"status", "sent_on", "sent_to", "drive_url", "note"}: return J({"message": "colonna non permessa"}, 403)
            fid = q["id"][0][3:]
            for r in fl:
                if r["id"] == fid: r.update(body)
            return route.fulfill(status=204, headers=CORS)
        if req.method == "DELETE":
            fid = q["id"][0][3:]; store["forms"] = [r for r in fl if r["id"] != fid]
            return route.fulfill(status=204, headers=CORS)
    if table == "agent_log": return J([{"at": "2026-11-27T19:37:00Z", "routine": "controllo serale", "summary": "Chiesta conferma del 27.11"}])
    return J({"message": "non gestito " + p}, 404)

srv = subprocess.Popen([sys.executable, "-m", "http.server", "8790", "--bind", "127.0.0.1"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
SEED = {"profile": {"richiedente": "Diasio Davide", "domicilio": "Agno", "funzionario": "F"}, "children": ["Meryl Test", "Kyan Test"],
        "birthdates": {}, "entries": {"2026-11": {"Meryl Test": {"4": "pern", "5": "sing"}, "Kyan Test": {"4": "pern"}}},
        "notes": {"2026-11-25": "Eccezione chiesta da Meryl"}, "comboMode": False}

with sync_playwright() as p:
    br = p.chromium.launch(headless=True)
    errors = []
    def mk(seed=None, w=412):
        ctx = br.new_context(service_workers="block", viewport={"width": w, "height": 900})
        ctx.route(SB + "/**", handler)
        if seed is not None:
            ctx.add_init_script("if(!localStorage.getItem('diritti_visita_data_v1'))localStorage.setItem('diritti_visita_data_v1', %s);" % json.dumps(json.dumps(seed)))
        ctx.add_init_script("window.print = () => { window.__printed = (window.__printed||0)+1; };")
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and "406" not in m.text else None)
        pg.on("dialog", lambda d: d.accept(store.get("prompt_answer", "") or d.default_value) if d.type == "prompt" else d.accept())
        pg.clock.install(time="2026-11-27T10:00:00")
        return ctx, pg
    cell = lambda pg, d: pg.locator("#calGrid .daycell:not(.empty)").nth(d - 1)
    def wait_ok(pg, t=15):
        s = time.time()
        while time.time() - s < t:
            st = pg.evaluate("() => CloudSync.status()")
            if st["state"] == "ok" and st["pending"] == 0: return st
            pg.wait_for_timeout(250)
        return pg.evaluate("() => CloudSync.status()")
    def login(pg):
        pg.click("[data-action=open-settings]"); pg.fill("#syncEmail", EMAIL); pg.fill("#syncPassword", "x" * 14)
        pg.click("#syncSignIn"); st = wait_ok(pg); pg.click("[data-action=close-settings]"); pg.wait_for_timeout(200); return st

    store["settings"] = {"user_id": UID, "profile": {}, "children": ["Meryl Test", "Kyan Test"], "birthdates": {}, "schedule": {}}
    ctxA, A = mk(SEED)
    A.goto(URL); A.wait_for_timeout(1200)
    ck("dati locali esistenti non persi con la nuova versione", "pern" in cell(A, 4).get_attribute("class"))
    ck("nota esistente: segno ✎ sul 25", "has-note" in cell(A, 25).get_attribute("class"))
    ck("note del mese visibili", "Eccezione chiesta da Meryl" in A.inner_text("#notesList"))
    lbl = cell(A, 4).get_attribute("aria-label")
    ck("TalkBack: etichetta del giorno", lbl.startswith("4 novembre 2026") and "pernottamento" in lbl, lbl)
    st = login(A)
    ck("A: sincronizzato", st["state"] == "ok", st)
    ck("DB: nota caricata", store["notes"].get("2026-11-25") == "Eccezione chiesta da Meryl", store["notes"])
    wait_ok(A); A.wait_for_timeout(1500); wait_ok(A)
    ck("DB senza schema: il dispositivo lo carica", store["settings"] and store["settings"].get("schedule", {}).get("ref") == "2026-11-16", store["settings"])

    # nota con pressione lunga
    box = cell(A, 22).bounding_box()
    A.mouse.move(box["x"] + 10, box["y"] + 10); A.mouse.down(); A.wait_for_timeout(750); A.mouse.up(); A.wait_for_timeout(200)
    ck("pressione lunga apre la nota", A.is_visible("#noteModal"))
    ck("pressione lunga non cambia il giorno", "pern" not in cell(A, 22).get_attribute("class"))
    A.fill("#noteText", "Kyan resta anche domenica notte"); A.click("#noteSave"); wait_ok(A)
    ck("DB: nota del 22 salvata", store["notes"].get("2026-11-22") == "Kyan resta anche domenica notte", store["notes"])
    # modalità note e tastiera
    A.click("#notesBtn"); cell(A, 10).click(); A.wait_for_timeout(200)
    ck("modalità ✎ Note: il tocco apre la nota", A.is_visible("#noteModal")); A.click("#noteCancel"); A.click("#notesBtn")
    cell(A, 11).focus(); A.keyboard.press("Enter"); A.wait_for_timeout(200)
    ck("tastiera: Invio segna il giorno", "pern" in cell(A, 11).get_attribute("class"))
    wait_ok(A)
    ck("DB: giorno 11 segnato", store["visits"].get(("Meryl Test", "2026-11-11")) == "pern")
    # annulla
    cell(A, 12).click(); A.wait_for_timeout(200)
    ck("barra Annulla visibile", A.is_visible("#undoBar"))
    A.click("#undoBtn"); A.wait_for_timeout(200)
    ck("Annulla ripristina il giorno", "pern" not in cell(A, 12).get_attribute("class"))
    wait_ok(A)
    ck("DB: giorno 12 non presente dopo Annulla", ("Meryl Test", "2026-11-12") not in store["visits"], store["visits"])

    # impostazioni: chiudere senza salvare annulla l'aggiunta di un figlio
    A.click("[data-action=open-settings]"); A.click("[data-action=add-child]"); A.click("[data-action=close-settings]"); A.wait_for_timeout(200)
    ck("Chiudi senza salvare non aggiunge figli", A.evaluate("DATA.children.length") == 2, A.evaluate("DATA.children"))

    # secondo dispositivo
    ctxB, B = mk(None)
    B.goto(URL); B.wait_for_timeout(1000); login(B)
    ck("B: figli scaricati", "Meryl Test" in B.inner_text("#childSegCal"), (store["settings"], B.evaluate("DATA.children"), [c for c in store["calls"] if "settings" in c[1]]))
    ck("B: note scaricate", "Kyan resta anche domenica notte" in B.inner_text("#notesList"))
    # schema su dicembre
    B.click("[data-action=next-month]"); B.wait_for_timeout(200)
    B.click("#scheduleApply"); B.wait_for_timeout(300)
    # dic 2026: settimana A = 14 dic (ref 16 nov + 4 sett.) → lun 14 pern, mar 15 sing, ven 18 pern, sab 19 pern, dom 20 sing
    ck("schema: lun 14 dicembre pernottamento", "pern" in cell(B, 14).get_attribute("class"))
    ck("schema: mer 9 dicembre (sett. B) pernottamento", "pern" in cell(B, 9).get_attribute("class"))
    ck("schema: mer 16 dicembre (sett. A) vuoto", "pern" not in cell(B, 16).get_attribute("class"))
    wait_ok(B)
    dec = [k for k in store["visits"] if k[1].startswith("2026-12")]
    ck("DB: giorni di dicembre per entrambi i figli", len(dec) > 10 and {c for c, _ in dec} == {"Meryl Test", "Kyan Test"}, len(dec))
    # A riceve
    A.evaluate("CloudSync.syncNow()"); A.wait_for_timeout(1500)
    A.click("[data-action=next-month]"); A.wait_for_timeout(200)
    ck("A riceve lo schema di dicembre", "pern" in cell(A, 14).get_attribute("class"))
    A.click("[data-action=prev-month]")

    # storico con note
    A.click("[data-action=open-settings]"); A.click("#historyBtn"); A.wait_for_timeout(800)
    ck("storico leggibile", "pernottamento" in A.inner_text("#historyList"))
    A.click("[data-action=close-settings]")

    # prospetto
    A.click("[data-tab=summary]"); A.click("#reportBtn"); A.wait_for_timeout(300)
    txt = A.inner_text("#printArea") if A.evaluate("document.body.classList.contains('printing')") else A.evaluate("document.getElementById('printArea').textContent")
    ck("prospetto generato e stampa avviata", A.evaluate("window.__printed") == 1)
    ck("prospetto: dettaglio e note", "Kyan resta anche domenica notte" in txt and "Dettaglio dei giorni" in txt and "Totale anno" in txt, txt[:300])

    # sola lettura con note
    ctxC, C = mk(None)
    C.goto(URL + "#view=12345678-1234-1234-1234-123456789abc"); C.wait_for_timeout(1500)
    ck("sola lettura: note visibili", "Eccezione chiesta da Meryl" in C.inner_text("#notesList"))
    ck("sola lettura: Prospetto disponibile", (C.click("[data-tab=summary]") or True) and C.is_visible("#reportBtn"))
    C.click("[data-tab=calendar]"); box = cell(C, 3).bounding_box()
    C.mouse.move(box["x"] + 5, box["y"] + 5); C.mouse.down(); C.wait_for_timeout(700); C.mouse.up()
    ck("sola lettura: pressione lunga non apre note", not C.is_visible("#noteModal"))

    # recupero password
    ctxD, D = mk(None)
    D.goto(URL + "#access_token=" + TOKEN + "&expires_in=3600&refresh_token=r2&token_type=bearer&type=recovery"); D.wait_for_timeout(2000)
    ck("link e-mail: riquadro nuova password", D.is_visible("#pwResetBox"))
    ck("link e-mail: token tolto dall'indirizzo", "access_token" not in D.url, D.url)
    D.fill("#newPassword", "NuovaPassword-2026"); D.click("#pwResetSave"); D.wait_for_timeout(800)
    ck("nuova password inviata", store.get("newpw") == "NuovaPassword-2026")
    D.goto(URL); D.wait_for_timeout(800)
    D.click("[data-action=open-settings]"); D.click("#syncSignOut"); D.wait_for_timeout(500)
    D.fill("#syncEmail", EMAIL); D.click("#syncForgot"); D.wait_for_timeout(600)
    ck("Password dimenticata invia l'e-mail", store.get("recover") is True)

    ctxE, E = mk(None)
    E.goto(URL); E.wait_for_timeout(800)
    E.click("[data-action=open-settings]"); E.fill("#syncEmail", EMAIL); E.fill("#syncPassword", "x" * 14); E.click("#syncSignIn")
    wait_ok(E); E.wait_for_timeout(300)
    names = E.evaluate("[...document.querySelectorAll('#childList .child-name')].map(i=>i.value)")
    ck("Impostazioni aperte durante l'accesso: modulo aggiornato", names == ["Meryl Test", "Kyan Test"], names)
    E.click("[data-action=save-settings]"); wait_ok(E)
    ck("Salva subito dopo l'accesso non sovrascrive i figli", store["settings"]["children"] == ["Meryl Test", "Kyan Test"], store["settings"]["children"])
    # navigazione e tasto indietro ancora funzionanti
    E.click("[data-tab=summary]"); E.go_back(); E.wait_for_timeout(200)
    ck("tasto Indietro torna al Calendario", E.evaluate("currentTab()") == "calendar")
    ck("27 novembre: nessun promemoria", not A.is_visible("#reminderBar"))
    store["agent"] = [
      {"id": 1, "created_at": "2026-11-27T19:37:00Z", "kind": "conferma_giorno", "priority": "alta", "title": "Confermi il pernottamento di Kyan il 30.11?", "body": "Secondo lo schema lunedì 30 è un tuo giorno.", "payload": {"child": "Kyan Test", "day": "2026-11-30", "kind": "pern"}, "link": None, "due_date": None, "status": "aperta", "expires_at": None},
      {"id": 2, "created_at": "2026-11-27T07:13:00Z", "kind": "bozza", "priority": "normale", "title": "E-mail della scuola: bozza pronta", "body": "Ho preparato la risposta in Gmail.", "payload": {}, "link": "https://mail.google.com/", "due_date": "2026-12-02", "status": "aperta", "expires_at": None}]
    A.evaluate("CloudSync.syncNow()"); A.wait_for_timeout(1500)
    ck("richieste dell'agente visibili", A.is_visible("#agentInbox") and "(2)" in A.inner_text("#agentCount"), A.inner_text("#agentInbox") if A.is_visible("#agentInbox") else "nascosto")
    ck("richiesta alta priorità in cima", "Kyan" in A.locator(".agent-card").first.inner_text())
    A.locator(".agent-card").first.locator("button", has_text="Sì, segna").click(); A.wait_for_timeout(300); wait_ok(A)
    ck("conferma: giorno 30 segnato nel DB come modifica dell'utente", store["visits"].get(("Kyan Test", "2026-11-30")) == "pern", store["visits"].get(("Kyan Test", "2026-11-30")))
    ck("conferma: risposta registrata", store["agent"][0]["status"] == "risposta" and store["agent"][0]["answer"] == "sì", store["agent"][0])
    A.locator(".agent-card").first.locator("button", has_text="Visto").click(); A.wait_for_timeout(800)
    ck("Visto: richiesta chiusa e riquadro nascosto", store["agent"][1]["status"] == "chiusa" and not A.is_visible("#agentInbox"))
    A.click("[data-action=open-settings]"); A.click("#agentLogBtn"); A.wait_for_timeout(600)
    ck("registro agente visibile", "Chiesta conferma" in A.inner_text("#agentLogList")); A.click("[data-action=close-settings]")
    # ── Pratiche e scadenze (fase C): sola lettura, esclude le conferme di un giorno ──
    store["agent"] += [
      {"id": 3, "created_at": "2026-11-10T08:00:00Z", "kind": "scadenza", "priority": "alta", "title": "Dichiarazione imposte 2025", "body": "SEGRETO-NON-LEGGERE", "payload": {"x": "SEGRETO-PAYLOAD"}, "link": "https://esempio.ch/pratiche/imposte", "due_date": "2026-11-20", "status": "aperta", "expires_at": None, "answer": None, "answered_at": None},
      {"id": 4, "created_at": "2026-10-01T08:00:00Z", "kind": "scadenza", "priority": "normale", "title": "Proroga imposte 2025", "body": "", "payload": {}, "link": "https://esempio.ch/pratiche/imposte/", "due_date": "2026-10-31", "status": "chiusa", "expires_at": None, "answer": "Inviata la proroga il 30.10 (ricevuta nel mio Drive)", "answered_at": "2026-10-30T09:15:00Z"},
      {"id": 5, "created_at": "2026-11-25T08:00:00Z", "kind": "informazione", "priority": "bassa", "title": "Rinnovo  abbonamento TPL", "body": "", "payload": {}, "link": None, "due_date": "2026-12-15", "status": "aperta", "expires_at": None, "answer": None, "answered_at": None},
      {"id": 6, "created_at": "2026-09-25T08:00:00Z", "kind": "informazione", "priority": "bassa", "title": "rinnovo abbonamento tpl", "body": "", "payload": {}, "link": None, "due_date": "2026-10-15", "status": "risposta", "expires_at": None, "answer": "Fatto, pagato online", "answered_at": "2026-10-02T07:00:00Z"}]
    A.evaluate("CloudSync.syncNow()"); A.wait_for_timeout(1500)
    ck("Pratiche: riquadro presente e chiuso di default", A.locator("#pratiche").count() == 1 and A.is_visible("#pratiche > summary") and not A.is_visible("#pratList"))
    A.click("#pratiche > summary"); A.wait_for_timeout(200)
    pt = A.inner_text("#pratList")
    ck("Pratiche: conteggio aperte/chiuse nel titolo (conferme escluse)", "(2 aperte, 3 chiuse)" in A.inner_text("#pratCount"), A.inner_text("#pratCount"))
    ck("Pratiche: vista «Aperte» di default con 2 pratiche", A.locator("#pratList .prat-card").count() == 2 and "Dichiarazione imposte" in pt and "abbonamento" in pt.lower(), pt[:300])
    ck("Pratiche: la conferma di un giorno non compare", "Kyan" not in pt and "pernottamento" not in pt.lower())
    ck("Pratiche: ordinate per scadenza, in ritardo per prime e in evidenza", "Dichiarazione" in A.locator("#pratList .prat-card").first.inner_text() and "prat-late" in (A.locator("#pratList .prat-card").first.get_attribute("class") or "") and "scaduta il 20.11.2026" in pt, pt[:300])
    ck("Pratiche: link https aperto in nuova scheda con noopener", A.locator("#pratList a[href='https://esempio.ch/pratiche/imposte']").first.get_attribute("rel") == "noopener noreferrer")
    ck("Pratiche: titoli uguali (maiuscole/spazi diversi) = stessa pratica", "1 aperta · 1 chiusa" in A.locator("#pratList .prat-card", has_text="abbonamento").inner_text(), A.locator("#pratList .prat-card", has_text="abbonamento").inner_text())
    ck("Pratiche: «Aperte» non mostra la prova delle chiuse", "Prova:" not in pt)
    if os.environ.get("SCREENSHOT_DIR"):
        A.locator("#pratiche").scroll_into_view_if_needed(); A.wait_for_timeout(200)
        A.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"], "bilanciere_pratiche_aperte.png"), full_page=True)
    A.click("[data-prat=chiuse]"); A.wait_for_timeout(200)
    ct = A.inner_text("#pratList")
    ck("Pratiche: «Chiuse» mostra il testo della risposta come prova e la data", "Prova: «Inviata la proroga il 30.10 (ricevuta nel mio Drive)»" in ct and "Prova: «Fatto, pagato online»" in ct and "Prova: «visto»" in ct, ct[:400])
    ck("Pratiche: link con o senza barra finale = stessa pratica (un solo gruppo)", A.locator("#pratList .prat-card", has_text="imposte").count() == 1 and "1 aperta · 1 chiusa" in A.locator("#pratList .prat-card", has_text="imposte").inner_text(), ct[:300])
    if os.environ.get("SCREENSHOT_DIR"):
        A.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"], "bilanciere_pratiche_chiuse.png"), full_page=True)
    ck("Pratiche: filtro attivo segnalato (aria-pressed)", A.get_attribute("[data-prat=chiuse]", "aria-pressed") == "true" and A.get_attribute("[data-prat=aperte]", "aria-pressed") == "false")
    gets = [g for g in store.get("agent_gets", []) if g.get("kind") == "neq.conferma_giorno"]
    ck("Pratiche: lettura senza testo libero né payload (minimo dati)", gets and all("body" not in g["select"] and "payload" not in g["select"] for g in gets), gets[:1])
    ck("Pratiche: nessun testo riservato nel riquadro", "SEGRETO" not in A.locator("#pratiche").inner_text())
    ck("Pratiche: nessuna scrittura (solo GET e PATCH di risposte esistenti)", not [c for c in store["calls"] if c[1].endswith("/agent_requests") and c[0] in ("POST", "DELETE")])
    A.click("#pratiche > summary")
    store["agent"] = [r for r in store["agent"] if r["id"] in (1, 2)]
    # ── modulo Lavoro (Bilanciere) ──
    store["jobs"] = [
      {"id": "a1", "created_at": "2026-11-30T06:00:00Z", "company": "Atelier Orologi SA", "title": "Consulente di vendita orologeria", "location": "Lugano", "workload": "80-100", "sector": "lusso", "channel": "email", "url": "https://esempio.ch/a1", "score": 86, "score_reason": "Esperienza diretta in alta orologeria", "keywords": ["consulenza", "SAP"], "missing": [], "summary": "Vendita e servizio dopo vendita.", "status": "nuova", "draft_url": "https://mail.google.com/x", "letter_url": "javascript:alert(1)"},
      {"id": "a2", "created_at": "2026-11-30T06:01:00Z", "company": "Logistica Prova", "title": "Magazziniere", "location": "Bellinzona", "workload": "100", "sector": "logistica", "channel": "portale", "url": "https://esempio.ch/a2", "score": 40, "keywords": [], "missing": ["patente carrello elevatore"], "status": "nuova"},
      {"id": "a3", "created_at": "2026-11-10T06:00:00Z", "company": "Negozio Vecchio", "title": "Venditore", "location": "Agno", "workload": "60", "sector": "vendita", "channel": "email", "url": "https://esempio.ch/a3", "score": 60, "keywords": [], "missing": [], "status": "inviata", "sent_on": "2026-11-10", "portal_text": "Esperienza: consulente di vendita 10.2011-03.2023"}]
    A.click(".tab[data-tab=lavoro]"); A.wait_for_timeout(900)
    if os.environ.get("SCREENSHOT_DIR"):
        A.set_viewport_size({"width": 400, "height": 1100}); A.wait_for_timeout(300)
        A.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"], "bilanciere_lavoro.png"), full_page=False)
    ck("Lavoro: scheda visibile e badge 2 nuove", A.is_visible("#panel-lavoro") and A.inner_text("#jobTabBadge") == "2", A.inner_text("#jobTabBadge"))
    ck("Lavoro: ordinate per punteggio", "Atelier" in A.locator(".job-card").first.inner_text())
    ck("Lavoro: link non https scartato", A.locator(".job-card").first.locator("a", has_text="Lettera").count() == 0 and A.locator(".job-card").first.locator("a", has_text="Bozza Gmail").count() == 1)
    ck("Lavoro: requisito mancante evidenziato", "patente carrello" in A.locator(".job-card").nth(1).inner_text())
    A.locator(".job-card").first.locator("button", has_text="Candidati").click(); A.wait_for_timeout(500)
    ck("Lavoro: Candidati → da_preparare nel DB", store["jobs"][0]["status"] == "da_preparare", store["jobs"][0]["status"])
    store["prompt_answer"] = "troppo lontano"
    A.locator(".job-card").first.locator("button", has_text="Scarta").click(); A.wait_for_timeout(500)
    ck("Lavoro: Scarta con motivo", store["jobs"][1]["status"] == "scartata" and store["jobs"][1]["decision_reason"] == "troppo lontano", store["jobs"][1])
    store["prompt_answer"] = ""
    ck("Lavoro: Da fare mostra il fascicolo in preparazione", "prepara CV" in A.inner_text("#jobList"))
    A.click(".job-filter[data-group=attesa]"); A.wait_for_timeout(200)
    txt = A.inner_text("#jobList")
    ck("Lavoro: testi per il portale disponibili", A.locator(".job-portal").count() == 1)
    ck("Lavoro: In attesa mostra l'invio vecchio con avviso 14 giorni", "14 giorni" in txt and "Negozio Vecchio" in txt, txt[:300])
    ck("Lavoro: riepilogo In attesa = 1", "1" in A.locator(".job-stat.tone-attesa").inner_text())
    A.reload(); A.wait_for_timeout(1500); A.click(".tab[data-tab=lavoro]"); A.wait_for_timeout(600)
    ck("Lavoro: badge aggiornato a 0 dopo le decisioni", A.is_hidden("#jobTabBadge"))
    # ── bozza Gmail e annunci scaduti ──
    store["jobs"].append({"id": "a4", "created_at": "2026-11-30T06:02:00Z", "company": "Boutique Prova", "title": "Sales Associate", "location": "Lugano", "workload": "100", "sector": "lusso", "channel": "email", "url": "https://esempio.ch/a4", "score": 75, "keywords": [], "missing": [], "status": "nuova", "want_draft": False})
    store["jobs"].append({"id": "a5", "created_at": "2026-11-20T06:02:00Z", "company": "Chiusa SA", "title": "Venditrice", "location": "Locarno", "workload": "50", "sector": "vendita", "channel": "email", "url": "https://esempio.ch/a5", "score": 55, "keywords": [], "missing": [], "status": "scaduta", "last_checked": "2026-11-30T05:00:00Z", "check_note": "pagina rimossa (404)"})
    A.click("#jobRefresh"); A.wait_for_timeout(700); A.click(".job-filter[data-group=fare]"); A.wait_for_timeout(200)
    card4 = A.locator(".job-card", has_text="Boutique Prova")
    card4.locator("button", has_text="Prepara bozza Gmail").click(); A.wait_for_timeout(500)
    j4 = [j for j in store["jobs"] if j["id"] == "a4"][0]
    ck("Lavoro: Prepara bozza → want_draft e da_preparare", j4.get("want_draft") is True and j4["status"] == "da_preparare", j4)
    ck("Lavoro: bozza richiesta mostrata", "Bozza Gmail richiesta" in A.locator(".job-card", has_text="Boutique Prova").inner_text())
    # ── ok all'invio dall'app ──
    store["jobs"].append({"id": "a6", "created_at": "2026-12-03T06:02:00Z", "company": "Portale Prova", "title": "Front Office", "location": "Mezzovico", "workload": "100", "sector": "servizio_clienti", "channel": "portale", "url": "https://esempio.ch/a6", "score": 60, "keywords": [], "missing": [], "status": "pronta", "want_send": False})
    A.click("#jobRefresh"); A.wait_for_timeout(700); A.click(".job-filter[data-group=fare]"); A.wait_for_timeout(200)
    c6 = A.locator(".job-card", has_text="Portale Prova")
    ck("Lavoro: pronta in giallo «Tocca a te» e in cima", "tone-tuo" in (c6.get_attribute("class") or "") and "Tocca a te" in c6.inner_text() and "Portale Prova" in A.locator(".job-card").first.inner_text())
    ck("Lavoro: riepilogo Tocca a te = 1", A.locator(".job-stat.tone-tuo .v").inner_text() == "1")
    if os.environ.get("SCREENSHOT_DIR"):
        A.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"], "bilanciere_lavoro_pronta.png"), full_page=False)
    A.locator(".job-card", has_text="Portale Prova").locator("button", has_text="Invia tu").click(); A.wait_for_timeout(500)
    j6 = [j for j in store["jobs"] if j["id"] == "a6"][0]
    ck("Lavoro: Invia tu → want_send con data, stato invariato", j6.get("want_send") is True and bool(j6.get("want_send_at")) and j6["status"] == "pronta", j6)
    ck("Lavoro: invio autorizzato mostrato", "Invio autorizzato" in A.locator(".job-card", has_text="Portale Prova").inner_text())
    A.locator(".job-card", has_text="Portale Prova").locator("button", has_text="Annulla").click(); A.wait_for_timeout(500)
    ck("Lavoro: annulla invio → want_send false", j6.get("want_send") is False, j6)
    store["jobs"].append({"id": "a7", "created_at": "2026-12-01T06:02:00Z", "company": "Offerta Prova SA", "title": "Client Advisor", "location": "Lugano", "workload": "100", "sector": "lusso", "channel": "portale", "url": "https://esempio.ch/a7", "score": 80, "keywords": [], "missing": [], "status": "offerta", "sent_on": "2026-12-01"})
    A.click("#jobRefresh"); A.wait_for_timeout(700)
    A.click(".job-stat.tone-esito"); A.wait_for_timeout(200)
    ck("Lavoro: offerta ricevuta in Esiti (non in Archivio), in verde", "Offerta Prova" in A.inner_text("#jobList") and "tone-esito" in (A.locator(".job-card", has_text="Offerta Prova").get_attribute("class") or ""))
    A.click(".job-filter[data-group=archivio]"); A.wait_for_timeout(200)
    ck("Lavoro: scaduta in Archivio con motivo", "pagina rimossa" in A.inner_text("#jobList") and "Annuncio scaduto" in A.inner_text("#jobList"))
    # ── archivio moduli controfirmati ──
    store["forms"] = [
      {"id": "f1", "month": "2026-11-01", "child": "Kyan Test", "status": "controfirmato", "page": 1, "storage_path": UID + "/2026-11/k.jpg", "filename": "k.jpg", "mime": "image/jpeg", "size_bytes": 250000, "sent_on": None, "sent_to": None, "source": "chat", "drive_url": None, "note": "Da inviare"},
      {"id": "f2", "month": "2026-10-01", "child": "Meryl Test", "status": "inviato", "page": 1, "storage_path": UID + "/2026-10/m.pdf", "filename": "m.pdf", "mime": "application/pdf", "size_bytes": 300000, "sent_on": "2026-11-02", "sent_to": "ufficiosociale@agno.ch", "source": "bluewin", "drive_url": "https://drive.google.com/file/d/x/view", "note": None}]
    A.click(".tab[data-tab=generate]"); A.wait_for_timeout(900)
    at = A.inner_text("#archList")
    ck("Archivio: mesi e stati visibili", "Novembre 2026" in at and "Ottobre 2026" in at and "da inviare" in at and "Inviato il 02.11.2026" in at, at[:300])
    ck("Archivio: link Drive https", A.locator("#archList a", has_text="Drive").count() == 1)
    A.locator(".arch-item", has_text="Kyan").locator("button", has_text="Vedi").click(); A.wait_for_timeout(600)
    ck("Archivio: Vedi apre l'anteprima", A.is_visible(".arch-viewer img"))
    A.click(".arch-viewer button"); A.wait_for_timeout(200)
    with A.expect_download() as dl:
        A.locator(".arch-item", has_text="Meryl").locator("button", has_text="Scarica").click()
    ck("Archivio: Scarica con nome leggibile", dl.value.suggested_filename == "Diritti_di_visita_Ottobre_2026_Meryl.pdf", dl.value.suggested_filename)
    A.locator(".arch-item", has_text="Kyan").locator("button", has_text="Segna inviato").click(); A.wait_for_timeout(700)
    f1 = [f for f in store["forms"] if f["id"] == "f1"][0]
    ck("Archivio: Segna inviato salva stato e destinatario", f1["status"] == "inviato" and f1["sent_to"] == "ufficiosociale@agno.ch", f1)
    A.click(".arch-addbox summary"); A.fill("#archMonth", "2026-09"); A.select_option("#archChild", "Meryl Diasio")
    A.set_input_files("#archFile", files=[{"name": "settembre.jpg", "mimeType": "image/jpeg", "buffer": b"\xff\xd8\xff\xe0prova"}])
    A.click("#archAdd"); A.wait_for_timeout(900)
    nf = [f for f in store["forms"] if f.get("filename") == "settembre.jpg"]
    ck("Archivio: Aggiungi carica file e riga nel mese giusto", len(nf) == 1 and nf[0]["month"] == "2026-09-01" and any(k.startswith(UID + "/2026-09/") for k in store.get("objects", {})), nf)
    if os.environ.get("SCREENSHOT_DIR"):
        A.set_viewport_size({"width": 400, "height": 1400}); A.locator("#archTitle").scroll_into_view_if_needed(); A.wait_for_timeout(300)
        A.screenshot(path=os.path.join(os.environ["SCREENSHOT_DIR"], "bilanciere_archivio.png"), full_page=False)
    ctxF, F = mk(SEED)
    F.clock.install(time="2026-11-29T09:00:00") if False else None
    F.close(); ctxF.close()
    ctxF = br.new_context(service_workers="block"); F = ctxF.new_page(); F.clock.install(time="2026-12-02T09:00:00")
    F.on("pageerror", lambda e: errors.append(str(e)))
    F.goto(URL); F.wait_for_timeout(800)
    ck("2 dicembre: promemoria moduli di novembre", F.is_visible("#reminderBar") and "novembre 2026" in F.inner_text("#reminderText"))
    F.click("#reminderGo"); F.wait_for_timeout(200)
    ck("Vai ai moduli: scheda Moduli su novembre", F.evaluate("currentTab()") == "generate" and "Novembre 2026" in F.inner_text("#monthLabelGen"))
    F.click("#reminderDone"); F.reload(); F.wait_for_timeout(800)
    ck("Fatto: il promemoria non ricompare", not F.is_visible("#reminderBar"))
    ck("nessun errore JavaScript", not errors, errors[:5])
    br.close()
srv.terminate()
print(f"\n{sum(res)}/{len(res)} controlli superati")
sys.exit(0 if res and all(res) else 1)  # codice di uscita per la CI
