# NewCalendar: memoria di progetto (leggila prima di lavorare)

Se questo file e il repo divergono, fidati del repo e correggi il file. Il `README.md` è la fonte dettagliata.

## Cos'è
**Bilanciere** (dal 30.11.2026, prima «Calendario Diritti di Visita»): modulo **Figli** =  app web (PWA) per segnare i giorni di visita di ogni figlio e generare in PDF i moduli mensili ufficiali «Richiesta prestazione speciale per diritti di visita» (USSI/URAR, Cantone Ticino), già compilati e da firmare a mano. Modulo **Lavoro** (fase 1, ramo `bilanciere-fase1`): scheda con le offerte di lavoro scritte dall'agente in `job_offers`; Davide decide (Candidati, Più tardi, Scarta, Inviata, esiti). Nessun dato dei figli nel modulo Lavoro.

## Privacy (non negoziabile)
Sono dati sensibili di minori. Dal 27.11.2026, su decisione di Davide, i dati possono essere sincronizzati **solo** nel suo database Supabase privato `diritti-visita` (Zurigo), con RLS, un solo account e storico immutabile. Nessun altro server, nessuna analisi, nessun tracciamento, nessuna condivisione salvo i link di sola lettura creati da lui (revocabili, con scadenza). L'app deve continuare a funzionare anche senza cloud.

## Struttura
`index.html` (markup), `app.css`, `app-core.js` (logica: calendario, dati, PDF), `app-sync.js` (cloud, storico, sola lettura), `app-lavoro.js` (modulo Lavoro), `supabase/lavoro.sql` (tabelle `job_offers`, `job_events`), `app-extra.js` (note, annulla, schema, prospetto, promemoria), `tools/genera-moduli.cjs`, `.github/workflows/database-attivo.yml`, `tests/collaudo_app_simulato.py`, `cloud-config.js` (URL + chiave pubblica), `supabase.min.js`, `supabase/schema.sql`, `tests/collaudo_sync.py`, `app-events.js`, `app-bootstrap.js`, `app-pdf.js` + `pdf-lib.min.js` (PDF solo alla generazione), `modulo-ufficiale.pdf` (modulo in bianco compilabile), `sw.js` (offline), `manifest.json` e `icon-*.png`. `node_modules/` e i report di audit non fanno parte dell'app e non vanno pubblicati.

## Pubblicazione
Descritta nel README: GitHub Pages (`main`, root; file `.nojekyll` presente). Non verificato dalla sessione che il sito sia attivo oggi.

## Regole di lavoro dell'utente
Italiano, chiaro e operativo. Distinguere dati da inferenze. Dire cosa fa l'utente e cosa fa Claude. Se manca un'informazione importante, chiedere prima. Non pubblicare, inviare o cancellare senza conferma. Nessun token o chiave segreta in chat o nei file (la publishable key Supabase in `cloud-config.js` è pubblica per definizione ed è ammessa). Una sola sessione di lavoro alla volta, con titolo «NewCalendar – …».

## Database (Supabase `diritti-visita`, ref `cbsqavoengtdloirtxxz`)
Tabelle: `visits` (user_id, child, day, kind 'pern'|'sing'), `day_notes` (user_id, day, note), `app_settings` (con `schedule`), `visits_audit` (storico, scritto da trigger, non modificabile dai client), `share_links` (token, scadenza, revoca). Funzioni pubbliche: `get_shared_calendar(token)` e `ping()`. Modulo Lavoro (dopo la migrazione `modulo_lavoro`): `job_offers` (app: solo lettura e update di status, decision_reason, sent_on, response, notes; insert/update completi solo dall'agente con SQL di amministrazione) e `job_events` (storico dei cambi di stato, scritto da trigger). Non creare utenti di prova: il trigger lo impedisce; per collaudi usare `tests/collaudo_app_simulato.py` o transazioni con rollback. Trigger `un_solo_proprietario` su `auth.users`. Le correzioni fatte da Claude via SQL compaiono nello storico come «amministrazione SQL».

## Agente automatico (senza costi, attività programmate di Claude)
- Controllo serale (20:37) e riepilogo mattutino (07:13, il lunedì anche settimanale) + attività mensile del 1° (08:47).
- L'agente scrive SOLO in `agent_requests` e `agent_log`; non modifica `visits`/`day_notes`: le conferme le applica l'app quando Davide preme «Sì».
- Non invia e-mail (solo bozze Gmail), non cancella nulla.
- Google Calendar (autorizzato da Davide il 30.11.2026, solo riepilogo mattutino): può segnare come eseguito un evento operativo creato da Davide (invio, spedizione, termine, firma, ritiro, consegna) solo con una prova di Davide stesso: richiesta chiusa da lui in `agent_requests`, e-mail inviata da lui al destinatario dell'evento, oppure nota in `day_notes`. Le e-mail ricevute da terzi non sono prova. Modo: prefisso «✅ FATTO – » nel titolo, colore grigio (8), nota «✅ ESEGUITO: <prova e data>» in fondo alla descrizione, promemoria tolti, nessuna notifica; chiude anche la richiesta collegata. Vietato cancellare eventi, spostare date, creare eventi con invitati, toccare udienze, convocazioni e attività dei figli. Prova assente o parziale: non tocca l'evento e crea in `agent_requests` la domanda «Confermi che … è fatta?».
