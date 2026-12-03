// ══════════════════════════════════════════════════════════════════════
// MODULO LAVORO (Bilanciere, fase 1)
//
// Mostra le offerte che l'agente del mattino scrive nella tabella
// public.job_offers e permette a Davide di decidere: Candidati, Più tardi,
// Scarta, Segna inviata, esiti. L'app non crea né cancella offerte: lo fa
// solo l'agente con SQL di amministrazione. Nessun dato dei figli qui.
//
// Offline: l'ultimo elenco scaricato resta consultabile (localStorage);
// le decisioni richiedono la rete e l'accesso al cloud.
// Dipende da: window.CloudSync (app-sync.js), toast() di app-core.js.
// ══════════════════════════════════════════════════════════════════════
(() => {
  "use strict";

  const CACHE_KEY = "bilanciere_lavoro_cache_v1";
  const COLS = "id,created_at,updated_at,company,title,location,workload,sector,source,url,channel,contact_email,posted_on,start_on,score,score_reason,keywords,missing,summary,status,decision_reason,letter_url,cv_url,draft_url,portal_text,sent_on,response,notes,last_checked,check_note,want_draft,want_send,want_send_at";
  // Stessa logica del registro Google Sheets (03.12.2026):
  // ① Da fare · ② In attesa di risposta · ③ Esiti · Archivio.
  // L'ordine degli stati in ogni elenco è anche l'ordine delle schede.
  const GROUPS = {
    fare: { label: "Da fare", states: ["pronta", "nuova", "piu_tardi", "da_preparare"] },
    attesa: { label: "In attesa", states: ["inviata"] },
    esiti: { label: "Esiti", states: ["offerta", "colloquio", "risposta", "rifiutata", "nessuna_risposta"] },
    archivio: { label: "Archivio", states: ["scartata", "scaduta"] },
  };
  // Colori come nel registro: giallo = tocca a te, azzurro = da valutare o in
  // preparazione, verde = risposta/colloquio/offerta, grigio = chiusa.
  function tone(o) {
    if (o.status === "pronta") return o.want_send ? "agente" : "tuo";
    if (["nuova", "piu_tardi", "da_preparare"].includes(o.status)) return "valuta";
    if (o.status === "inviata") return "attesa";
    if (["risposta", "colloquio", "offerta"].includes(o.status)) return "esito";
    return "chiusa";
  }
  const STATUS_LABEL = {
    nuova: "Nuova", piu_tardi: "Più tardi", scartata: "Scartata", da_preparare: "Fascicolo in preparazione",
    pronta: "Pronta da inviare", inviata: "Inviata", risposta: "Risposta ricevuta", colloquio: "Colloquio",
    offerta: "Offerta ricevuta", rifiutata: "Rifiutata", nessuna_risposta: "Nessuna risposta", scaduta: "Annuncio scaduto",
  };
  const SECTOR_LABEL = { lusso: "Orologeria e lusso", vendita: "Vendita", servizio_clienti: "Servizio clienti", logistica: "Logistica", altro: "Altro" };
  const CHANNEL_LABEL = { email: "E-mail", portale: "Portale", agenzia: "Agenzia", spontanea: "Spontanea" };

  const $ = (id) => document.getElementById(id);
  let group = "fare";
  let offers = readCache();
  let loading = false;

  function readCache() {
    try { const v = JSON.parse(localStorage.getItem(CACHE_KEY) || "null"); return v && Array.isArray(v.list) ? v.list : []; }
    catch (_) { return []; }
  }
  function writeCache(list) {
    try { localStorage.setItem(CACHE_KEY, JSON.stringify({ at: new Date().toISOString(), list })); } catch (_) { /* spazio pieno: si continua */ }
  }
  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function button(label, cls, fn, aria) {
    const b = el("button", "btn " + (cls || ""), label);
    b.type = "button";
    if (aria) b.setAttribute("aria-label", aria);
    b.addEventListener("click", fn);
    return b;
  }
  function safeUrl(u) { return typeof u === "string" && /^https:\/\//.test(u) ? u : null; }
  function swiss(d) {
    if (!d || !/^\d{4}-\d{2}-\d{2}/.test(d)) return "";
    return `${d.slice(8, 10)}.${d.slice(5, 7)}.${d.slice(0, 4)}`;
  }
  function today() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }
  function daysSince(d) {
    if (!d) return null;
    return Math.floor((Date.now() - new Date(d + "T12:00:00").getTime()) / 864e5);
  }
  function note(msg) { if (typeof toast === "function") toast(msg); }

  async function refresh() {
    const sync = window.CloudSync;
    const sb = sync && sync.client();
    if (!sb) { render(); return; }
    if (loading) return;
    loading = true;
    try {
      const { data, error } = await sb.from("job_offers").select(COLS).order("created_at", { ascending: false }).limit(300);
      if (error) { render(error.message || "Errore"); return; }
      offers = data || [];
      writeCache(offers);
      render();
    } finally {
      loading = false;
    }
  }

  async function update(o, patch, msg) {
    const sb = window.CloudSync && window.CloudSync.client();
    if (!sb) { note("Serve l'accesso al cloud (Impostazioni → Cloud)"); return; }
    const { error } = await sb.from("job_offers").update(patch).eq("id", o.id);
    if (error) { note("⚠ Non salvato: " + (error.message || "errore")); return; }
    Object.assign(o, patch);
    writeCache(offers);
    render();
    if (msg) note(msg);
  }

  function ask(text, def) {
    const v = prompt(text, def || "");
    return v == null ? null : v.trim().slice(0, 300);
  }

  function draftButton(o) {
    if (safeUrl(o.draft_url)) return null;
    if (o.want_draft) return button("⏳ Bozza richiesta", "ghost", () => update(o, { want_draft: false }, "Richiesta di bozza annullata"), "Annulla la richiesta di bozza per " + o.title);
    return button("📨 Prepara bozza Gmail", "primary", () => {
      const patch = { want_draft: true };
      if (o.status === "nuova" || o.status === "piu_tardi") { patch.status = "da_preparare"; patch.decision_reason = null; }
      update(o, patch, "Richiesta inviata: l'agente prepara lettera, CV e bozza Gmail da dd85 entro il prossimo giro (13:47 o 06:52).");
    }, "Prepara la candidatura completa in bozza Gmail per " + o.title);
  }

  function actionsFor(o) {
    const acts = [];
    if (["nuova", "piu_tardi", "da_preparare", "pronta"].includes(o.status) && o.channel !== "portale") {
      const d = draftButton(o); if (d) acts.push(d);
    }
    switch (o.status) {
      case "nuova":
      case "piu_tardi":
        acts.push(button("✓ Candidati", "primary", () => update(o, { status: "da_preparare", decision_reason: null }, "Il fascicolo arriva al prossimo giro dell'agente"), "Candidati a " + o.title));
        if (o.status === "nuova") acts.push(button("⏳ Più tardi", "ghost", () => update(o, { status: "piu_tardi" }), "Rimanda " + o.title));
        acts.push(button("✗ Scarta", "ghost", () => {
          const r = ask("Perché la scarti? (aiuta l'agente a scegliere meglio)", "");
          if (r === null) return;
          update(o, { status: "scartata", decision_reason: r || null }, "Scartata");
        }, "Scarta " + o.title));
        break;
      case "da_preparare":
        acts.push(button("↩ Annulla", "ghost", () => update(o, { status: "nuova" }), "Annulla la candidatura a " + o.title));
        break;
      case "pronta":
        if (o.want_send) acts.push(button("⏳ Invio richiesto · Annulla", "ghost", () => update(o, { want_send: false, want_send_at: null }, "Richiesta di invio annullata"), "Annulla la richiesta di invio per " + o.title));
        else acts.push(button("🚀 Invia tu", "primary", () => {
          if (!confirm("Confermi l'invio della candidatura a " + o.company + " (" + o.title + ")?\nL'agente la invia sul portale con lettera firmata, CV e diploma AFC alla prossima esecuzione sul PC (06:52 o 13:47). Password, captcha e condizioni d'uso restano a te.")) return;
          update(o, { want_send: true, want_send_at: new Date().toISOString() }, "Ok registrato: l'agente la invia alla prossima esecuzione sul PC.");
        }, "Autorizza l'agente a inviare la candidatura a " + o.title));
        acts.push(button("📤 Segna inviata", "primary", () => update(o, { status: "inviata", sent_on: today() }, "Segnata come inviata oggi"), "Segna inviata " + o.title));
        acts.push(button("✗ Non la invio", "ghost", () => {
          const r = ask("Motivo (facoltativo):", "");
          if (r === null) return;
          update(o, { status: "scartata", decision_reason: r || null });
        }));
        break;
      case "inviata":
        acts.push(button("✉ Risposta", "primary", () => {
          const r = ask("Cosa hanno risposto? (breve)", "");
          if (r === null) return;
          update(o, { status: "risposta", response: r || null });
        }));
        acts.push(button("🗓 Colloquio", "", () => {
          const r = ask("Data e ora del colloquio:", "");
          if (r === null) return;
          update(o, { status: "colloquio", response: r || null }, "Colloquio registrato");
        }));
        acts.push(button("✗ Rifiutata", "ghost", () => update(o, { status: "rifiutata" })));
        break;
      case "risposta":
      case "colloquio":
        if (o.status === "risposta") acts.push(button("🗓 Colloquio", "primary", () => {
          const r = ask("Data e ora del colloquio:", o.response || "");
          if (r === null) return;
          update(o, { status: "colloquio", response: r || null });
        }));
        acts.push(button("🎉 Offerta", "primary", () => update(o, { status: "offerta" }, "Ottima notizia")));
        acts.push(button("✗ Rifiutata", "ghost", () => update(o, { status: "rifiutata" })));
        break;
      default:
        if (o.status === "scaduta") acts.push(button("↩ È ancora aperta", "ghost", () => update(o, { status: "nuova" }), "Riporta tra le offerte da valutare " + o.title));
        if (o.status === "scartata") acts.push(button("↩ Riprendi", "ghost", () => update(o, { status: "nuova", decision_reason: null })));
    }
    acts.push(button("✎ Nota", "ghost", () => {
      const r = ask("Nota personale:", o.notes || "");
      if (r === null) return;
      update(o, { notes: r || null }, "Nota salvata");
    }, "Nota su " + o.title));
    return acts;
  }

  function card(o) {
    const c = el("article", "job-card st-" + o.status + " tone-" + tone(o));
    const pill = el("div", "job-pill tone-" + tone(o), (tone(o) === "tuo" ? "Tocca a te · " : tone(o) === "agente" ? "Invio affidato all'agente · " : "") + (STATUS_LABEL[o.status] || o.status));
    c.appendChild(pill);
    const head = el("div", "job-head");
    const sc = typeof o.score === "number" ? o.score : null;
    const badge = el("span", "job-score " + (sc == null ? "na" : sc >= 70 ? "hi" : sc >= 45 ? "mid" : "lo"), sc == null ? "—" : String(sc));
    badge.title = "Pertinenza stimata dall'agente (0-100)";
    badge.setAttribute("aria-label", sc == null ? "Pertinenza non valutata" : `Pertinenza ${sc} su 100`);
    head.appendChild(badge);
    const t = el("div", "job-titles");
    t.appendChild(el("div", "job-title", o.title));
    t.appendChild(el("div", "job-company", [o.company, o.location, o.workload ? (/%$/.test(o.workload) ? o.workload : o.workload + "%") : ""].filter(Boolean).join(" · ")));
    head.appendChild(t);
    c.appendChild(head);

    const meta = [];
    if (o.sector) meta.push(SECTOR_LABEL[o.sector] || o.sector);
    if (o.channel) meta.push(CHANNEL_LABEL[o.channel] || o.channel);
    if (o.posted_on) meta.push("pubblicata " + swiss(o.posted_on));
    if (o.sent_on) {
      const n = daysSince(o.sent_on);
      meta.push("inviata " + swiss(o.sent_on) + (n != null && n >= 0 ? ` (${n} g)` : ""));
    }
    if (meta.length) c.appendChild(el("div", "hist-meta", meta.join(" · ")));

    if (o.summary) c.appendChild(el("div", "job-summary", o.summary));
    if (o.score_reason) c.appendChild(el("div", "job-reason", "Perché: " + o.score_reason));
    if (o.keywords && o.keywords.length) {
      const k = el("div", "job-chips");
      k.setAttribute("aria-label", "Parole chiave dell'annuncio");
      o.keywords.slice(0, 12).forEach(w => k.appendChild(el("span", "job-chip", w)));
      c.appendChild(k);
    }
    if (o.missing && o.missing.length) c.appendChild(el("div", "job-missing", "⚠ Da verificare o mancante: " + o.missing.join(", ")));
    if (o.status === "scaduta") c.appendChild(el("div", "job-missing", "Annuncio non più disponibile" + (o.check_note ? ": " + o.check_note : "") + "."));
    else if (o.check_note && o.last_checked) c.appendChild(el("div", "job-missing", "Controllo dell'annuncio: " + o.check_note));
    if (o.last_checked) c.appendChild(el("div", "hist-meta", "Annuncio verificato il " + swiss(o.last_checked)));
    if (o.want_draft && !safeUrl(o.draft_url)) c.appendChild(el("div", "job-reason", "Bozza Gmail richiesta: arriva al prossimo giro dell'agente (13:47 o 06:52)."));
    if (o.want_send && o.status === "pronta") c.appendChild(el("div", "job-reason", "Invio autorizzato" + (o.want_send_at ? " il " + swiss(o.want_send_at) : "") + ": l'agente la invia alla prossima esecuzione sul PC (06:52 o 13:47)."));
    if (o.status === "da_preparare") c.appendChild(el("div", "job-reason", "L'agente prepara CV adattato, lettera e testi al prossimo giro."));
    if (o.status === "inviata" && daysSince(o.sent_on) >= 14) c.appendChild(el("div", "job-missing", "Nessuna risposta da 14 giorni o più: l'agente propone un sollecito."));
    if (o.response) c.appendChild(el("div", "job-reason", "Risposta / colloquio: " + o.response));
    if (o.decision_reason) c.appendChild(el("div", "job-reason", "Motivo: " + o.decision_reason));
    if (o.notes) c.appendChild(el("div", "job-reason", "Nota: " + o.notes));

    const links = el("div", "job-links");
    [["Annuncio", o.url], ["Lettera", o.letter_url], ["CV adattato", o.cv_url], ["Bozza Gmail", o.draft_url]].forEach(([lab, u]) => {
      const s = safeUrl(u);
      if (!s) return;
      const a = el("a", "linkbtn", "↗ " + lab);
      a.href = s; a.target = "_blank"; a.rel = "noopener noreferrer";
      links.appendChild(a);
    });
    if (links.childNodes.length) c.appendChild(links);

    if (o.portal_text) {
      const det = el("details", "job-portal");
      det.appendChild(el("summary", "", "Testi pronti per il portale"));
      det.appendChild(el("pre", "job-portal-text", o.portal_text));
      det.appendChild(button("⧉ Copia i testi", "ghost", async () => {
        try { await navigator.clipboard.writeText(o.portal_text); note("Testi copiati"); }
        catch (_) { note("Copia non riuscita: seleziona il testo a mano"); }
      }));
      c.appendChild(det);
    }

    const acts = el("div", "share-actions");
    actionsFor(o).forEach(b => acts.appendChild(b));
    c.appendChild(acts);
    return c;
  }

  function render(errorText) {
    const list = $("jobList");
    if (!list) return;
    const connected = !!(window.CloudSync && window.CloudSync.client());
    const counts = {};
    Object.keys(GROUPS).forEach(g => { counts[g] = offers.filter(o => GROUPS[g].states.includes(o.status)).length; });
    document.querySelectorAll(".job-filter[data-group]").forEach(b => {
      const g = b.dataset.group;
      b.classList.toggle("on", g === group);
      b.setAttribute("aria-pressed", g === group ? "true" : "false");
      b.textContent = `${GROUPS[g].label} (${counts[g]})`;
    });
    const n = (fn) => offers.filter(fn).length;
    const tuo = n(o => o.status === "pronta" && !o.want_send);
    const valuta = n(o => o.status === "nuova" || o.status === "piu_tardi");
    const attesa = n(o => o.status === "inviata");
    const esiti = n(o => ["risposta", "colloquio", "offerta"].includes(o.status));
    const nuove = n(o => o.status === "nuova") + tuo;
    const badge = $("jobTabBadge");
    if (badge) { badge.textContent = nuove ? String(nuove) : ""; badge.hidden = !nuove; }
    const sum = $("jobSummary");
    if (sum) {
      sum.textContent = "";
      [["tuo", "Tocca a te", tuo, "fare"], ["valuta", "Da valutare", valuta, "fare"], ["attesa", "In attesa", attesa, "attesa"], ["esito", "Risposte e colloqui", esiti, "esiti"]].forEach(([t, lab, v, g]) => {
        const b = el("button", "job-stat tone-" + t);
        b.type = "button";
        b.setAttribute("aria-label", `${lab}: ${v}. Apri l'elenco`);
        b.appendChild(el("span", "v", String(v)));
        b.appendChild(el("span", "l", lab));
        b.addEventListener("click", () => { group = g; render(); });
        sum.appendChild(b);
      });
    }

    const st = $("jobStatus");
    if (st) {
      if (errorText) st.textContent = "⚠ " + errorText;
      else if (!connected) st.textContent = offers.length ? "Senza cloud: vedi l'ultimo elenco salvato. Per decidere serve l'accesso (Impostazioni → Cloud)." : "Attiva la sincronizzazione (Impostazioni → Cloud) per ricevere le offerte dell'agente.";
      else st.textContent = "";
    }

    list.textContent = "";
    const order = GROUPS[group].states;
    const shown = offers.filter(o => order.includes(o.status)).sort((a, b) => {
      const sa = order.indexOf(a.status), sb2 = order.indexOf(b.status);
      if (sa !== sb2) return sa - sb2;
      // In attesa: le più vecchie in alto (sono quelle da sollecitare)
      if (group === "attesa") return (a.sent_on || "") < (b.sent_on || "") ? -1 : (a.sent_on || "") > (b.sent_on || "") ? 1 : 0;
      // pronte senza ok prima di quelle già affidate all'agente
      if (a.status === "pronta" && !!a.want_send !== !!b.want_send) return a.want_send ? 1 : -1;
      return (b.score ?? -1) - (a.score ?? -1) || (a.created_at < b.created_at ? 1 : -1);
    });
    if (!shown.length) {
      const empty = {
        fare: "Niente da fare adesso. L'agente cerca nei giorni feriali alle 06:52 e prepara i fascicoli alle 13:47.",
        attesa: "Nessuna candidatura in attesa di risposta.",
        esiti: "Ancora nessuna risposta, colloquio o rifiuto.",
        archivio: "Archivio vuoto.",
      };
      list.appendChild(el("div", "hint", empty[group] || "Nessuna candidatura in questo elenco."));
      return;
    }
    shown.forEach(o => list.appendChild(card(o)));
  }

  function init() {
    document.querySelectorAll(".job-filter[data-group]").forEach(b => b.addEventListener("click", () => { group = b.dataset.group; render(); }));
    const r = $("jobRefresh");
    if (r) r.addEventListener("click", () => refresh());
    render();
    setTimeout(refresh, 1500);
    // scorciatoie dell'icona (manifest): ?tab=lavoro | summary | generate
    try {
      const t = new URLSearchParams(location.search).get("tab");
      if (t && /^(calendar|summary|generate|lavoro)$/.test(t) && typeof showTab === "function") showTab(t);
    } catch (_) { /* nessuna scorciatoia */ }
  }

  window.Lavoro = Object.freeze({ refresh, render });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init, { once: true });
  else init();
})();
