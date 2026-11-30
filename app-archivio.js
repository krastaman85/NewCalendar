// ══════════════════════════════════════════════════════════════════════
// ARCHIVIO DEI MODULI CONTROFIRMATI (Bilanciere, modulo Figli)
//
// Elenco dei moduli firmati da Sandra e inviati (o da inviare) all'USSI /
// ufficio sociale. I file stanno nel bucket privato "moduli" del database
// di Zurigo (solo il proprietario li vede); le righe in public.visit_forms.
// Azioni: Vedi, Scarica, Inoltra (condivisione del telefono: WhatsApp,
// e-mail, Drive…), Segna inviato, Aggiungi (anche da Google Drive tramite
// il selettore di file del telefono), Elimina.
// Offline: resta visibile l'elenco (senza i file). Nessun altro server.
// Dipende da: window.CloudSync (app-sync.js), toast() di app-core.js.
// ══════════════════════════════════════════════════════════════════════
(() => {
  "use strict";

  const CACHE_KEY = "bilanciere_archivio_cache_v1";
  const BUCKET = "moduli";
  const COLS = "id,month,child,status,page,storage_path,filename,mime,size_bytes,sent_on,sent_to,source,drive_url,note";
  const MESI = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"];
  const DEFAULT_TO = "ufficiosociale@agno.ch";
  const $ = (id) => document.getElementById(id);
  let rows = readCache();
  let loading = false;

  function readCache() {
    try { const v = JSON.parse(localStorage.getItem(CACHE_KEY) || "null"); return v && Array.isArray(v.list) ? v.list : []; }
    catch (_) { return []; }
  }
  function writeCache(list) { try { localStorage.setItem(CACHE_KEY, JSON.stringify({ at: new Date().toISOString(), list })); } catch (_) { /* pieno */ } }
  function say(msg) { if (typeof window.toast === "function") window.toast(msg); else if (typeof toast === "function") toast(msg); }
  function el(tag, cls, text) { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; }
  function button(label, cls, fn, aria) {
    const b = el("button", "btn " + (cls || ""), label); b.type = "button";
    if (aria) b.setAttribute("aria-label", aria);
    b.addEventListener("click", fn); return b;
  }
  function swiss(d) { return d && /^\d{4}-\d{2}-\d{2}/.test(d) ? `${d.slice(8, 10)}.${d.slice(5, 7)}.${d.slice(0, 4)}` : ""; }
  function monthLabel(m) { return `${MESI[Number(m.slice(5, 7)) - 1]} ${m.slice(0, 4)}`; }
  function todayIso() { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`; }
  function client() { return window.CloudSync && window.CloudSync.client ? window.CloudSync.client() : null; }
  function setStatus(t) { const s = $("archStatus"); if (s) s.textContent = t || ""; }
  function niceName(r) {
    const ext = (r.filename.match(/\.[a-z0-9]+$/i) || [r.mime === "application/pdf" ? ".pdf" : ".jpg"])[0].toLowerCase();
    return `Diritti_di_visita_${MESI[Number(r.month.slice(5, 7)) - 1]}_${r.month.slice(0, 4)}_${r.child.split(" ")[0]}${r.page > 1 ? "_" + r.page : ""}${ext}`;
  }

  async function refresh() {
    const sb = client();
    if (!sb) { render(); setStatus(rows.length ? "Elenco salvato sul dispositivo: per aprire i file attiva il cloud." : "Per l'archivio dei moduli attiva il cloud (Impostazioni → Cloud)."); return; }
    if (loading) return; loading = true; setStatus("Aggiorno l'archivio…");
    try {
      const { data, error } = await sb.from("visit_forms").select(COLS).order("month", { ascending: false }).order("child").order("page");
      if (error) throw error;
      rows = data || []; writeCache(rows); setStatus(""); render();
    } catch (e) { setStatus("Archivio non aggiornato: " + (e.message || e)); render(); }
    finally { loading = false; }
  }

  async function blobOf(r) {
    const sb = client(); if (!sb) throw new Error("serve il cloud");
    const { data, error } = await sb.storage.from(BUCKET).download(r.storage_path);
    if (error) throw error;
    return data.type ? data : new Blob([data], { type: r.mime });
  }
  async function view(r) {
    try {
      const b = await blobOf(r); const url = URL.createObjectURL(b);
      if (r.mime.startsWith("image/")) {
        const ov = el("div", "arch-viewer"); ov.setAttribute("role", "dialog"); ov.setAttribute("aria-label", niceName(r));
        const img = el("img"); img.src = url; img.alt = `Modulo ${r.child} ${monthLabel(r.month)}`;
        const close = button("✕ Chiudi", "", () => { ov.remove(); URL.revokeObjectURL(url); }, "Chiudi l'anteprima");
        ov.appendChild(close); ov.appendChild(img); document.body.appendChild(ov);
      } else {
        const w = window.open(url, "_blank", "noopener");
        if (!w) download(r, b);
        setTimeout(() => URL.revokeObjectURL(url), 60000);
      }
    } catch (e) { say("Impossibile aprire il modulo: " + (e.message || e)); }
  }
  async function download(r, given) {
    try {
      const b = given || await blobOf(r); const url = URL.createObjectURL(b);
      const a = document.createElement("a"); a.href = url; a.download = niceName(r); document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (e) { say("Download non riuscito: " + (e.message || e)); }
  }
  async function share(r) {
    try {
      const b = await blobOf(r); const file = new File([b], niceName(r), { type: r.mime });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], title: niceName(r), text: `Modulo diritti di visita – ${r.child}, ${monthLabel(r.month)}` });
      } else { await download(r, b); say("Questo dispositivo non inoltra file: l'ho scaricato, allegalo dove vuoi."); }
    } catch (e) { if (e && e.name !== "AbortError") say("Inoltro non riuscito: " + (e.message || e)); }
  }
  async function markSent(r) {
    const sb = client(); if (!sb) return say("Serve il cloud.");
    const to = window.prompt("Inviato a (indirizzo):", r.sent_to || DEFAULT_TO); if (to == null) return;
    const when = window.prompt("Data di invio (AAAA-MM-GG):", todayIso()); if (when == null) return;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(when)) return say("Data non valida.");
    const { error } = await sb.from("visit_forms").update({ status: "inviato", sent_on: when, sent_to: to.trim().slice(0, 300) }).eq("id", r.id);
    if (error) return say("Non salvato: " + error.message);
    say("Segnato come inviato."); refresh();
  }
  async function remove(r) {
    const sb = client(); if (!sb) return say("Serve il cloud.");
    if (!window.confirm(`Eliminare definitivamente dall'archivio il modulo di ${r.child} (${monthLabel(r.month)})? Il file non si potrà recuperare.`)) return;
    const del = await sb.storage.from(BUCKET).remove([r.storage_path]);
    if (del.error) return say("File non eliminato: " + del.error.message);
    const { error } = await sb.from("visit_forms").delete().eq("id", r.id);
    if (error) return say("Riga non eliminata: " + error.message);
    say("Modulo eliminato."); refresh();
  }

  async function add() {
    const sb = client(); const uid = window.CloudSync && window.CloudSync.userId && window.CloudSync.userId();
    if (!sb || !uid) return say("Per aggiungere moduli attiva il cloud.");
    const month = $("archMonth").value, child = $("archChild").value, status = $("archState").value;
    const input = $("archFile"); const files = Array.from(input.files || []);
    if (!/^\d{4}-\d{2}$/.test(month)) return say("Scegli il mese.");
    if (!files.length) return say("Scegli il file (foto o PDF): dal telefono puoi prenderlo anche da Google Drive.");
    setStatus("Carico…");
    let page = rows.filter((r) => r.month.slice(0, 7) === month && r.child === child).reduce((m, r) => Math.max(m, r.page || 1), 0);
    for (const f of files) {
      if (f.size > 15 * 1024 * 1024) { say(`${f.name}: oltre 15 MB, saltato.`); continue; }
      const mime = f.type || (/\.pdf$/i.test(f.name) ? "application/pdf" : "image/jpeg");
      page = Math.min(9, page + 1);
      const safe = f.name.replace(/[^\w.\-]+/g, "_").slice(-60);
      const path = `${uid}/${month}/${child.split(" ")[0].toLowerCase()}-p${page}-${Date.now()}-${safe}`;
      const up = await sb.storage.from(BUCKET).upload(path, f, { contentType: mime, upsert: false });
      if (up.error) { setStatus(""); return say("Caricamento non riuscito: " + up.error.message); }
      const row = { user_id: uid, month: month + "-01", child, page, storage_path: path, filename: f.name.slice(0, 200), mime, size_bytes: f.size, status, source: "app" };
      if (status === "inviato") { row.sent_on = todayIso(); row.sent_to = DEFAULT_TO; }
      const { error } = await sb.from("visit_forms").insert(row);
      if (error) { setStatus(""); return say("Registrazione non riuscita: " + error.message); }
    }
    input.value = ""; say("Modulo aggiunto all'archivio."); refresh();
  }

  function render() {
    const box = $("archList"); if (!box) return;
    box.textContent = "";
    if (!rows.length) { box.appendChild(el("div", "hint", "Nessun modulo in archivio.")); return; }
    const months = [...new Set(rows.map((r) => r.month.slice(0, 7)))];
    const online = !!client();
    for (const m of months) {
      const g = el("div", "arch-month");
      g.appendChild(el("div", "arch-month-title", monthLabel(m)));
      for (const r of rows.filter((x) => x.month.slice(0, 7) === m)) {
        const card = el("div", "arch-item" + (r.status === "controfirmato" ? " todo" : ""));
        const head = el("div", "arch-head");
        head.appendChild(el("strong", "", r.child.split(" ")[0] + (r.page > 1 ? ` (${r.page})` : "")));
        head.appendChild(el("span", "arch-chip", r.status === "inviato"
          ? `Inviato${r.sent_on ? " il " + swiss(r.sent_on) : ""}${r.sent_to ? " a " + r.sent_to : ""}`
          : "Controfirmato · da inviare"));
        card.appendChild(head);
        card.appendChild(el("div", "arch-meta", `${r.mime === "application/pdf" ? "PDF" : "Foto"}${r.size_bytes ? " · " + Math.round(r.size_bytes / 1024) + " KB" : ""}`));
        if (r.note) card.appendChild(el("div", "arch-note", r.note));
        const acts = el("div", "arch-actions");
        if (online) {
          acts.appendChild(button("👁 Vedi", "", () => view(r), `Vedi il modulo di ${r.child}`));
          acts.appendChild(button("⬇ Scarica", "", () => download(r), `Scarica il modulo di ${r.child}`));
          acts.appendChild(button("↗ Inoltra", "", () => share(r), `Inoltra il modulo di ${r.child}`));
          if (r.status !== "inviato") acts.appendChild(button("✓ Segna inviato", "primary", () => markSent(r)));
        }
        if (r.drive_url && /^https:\/\//.test(r.drive_url)) {
          const a = el("a", "btn", "Drive"); a.href = r.drive_url; a.target = "_blank"; a.rel = "noopener"; acts.appendChild(a);
        }
        if (online) acts.appendChild(button("🗑", "ghost", () => remove(r), `Elimina il modulo di ${r.child}`));
        card.appendChild(acts);
        g.appendChild(card);
      }
      box.appendChild(g);
    }
  }

  function initForm() {
    const mi = $("archMonth"); if (mi && !mi.value) { const t = new Date(); mi.value = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}`; }
    const addBtn = $("archAdd"); if (addBtn) addBtn.addEventListener("click", add);
    const rb = $("archRefresh"); if (rb) rb.addEventListener("click", refresh);
  }

  document.addEventListener("DOMContentLoaded", () => { initForm(); render(); });
  window.Archivio = { refresh, render };
})();
