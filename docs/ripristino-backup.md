# Ripristino dal backup mensile su Drive

Procedura per rimettere nel database privato `diritti-visita` (Supabase, Zurigo) i dati salvati
nel backup mensile. **Contiene dati di minori**: segui i punti sulla privacy (sezione 7).

Convenzione di questo documento: **[Dato]** = osservato nel file di backup o nel repository;
**[Inferenza]** = deduzione da verificare; **[Tu]** = lo fa Davide; **[Claude]** = lo fa Claude,
solo se Davide lo chiede in quella sessione.

## 1. Cos'è il backup e dove sta

- **[Dato]** Cartella Drive `Diritti di visita – backup`, un file al mese: `NewCalendar_backup_AAAA-MM.json`
  (oggi esiste `NewCalendar_backup_2026-11.json`, creato il 01.12.2026 alle 08:48).
- **[Inferenza]** Lo crea l'attività programmata del 1° del mese (08:47, vedi `CLAUDE.md`): l'orario coincide, ma il testo
  dell'attività non è nel repository.
- **[Dato]** Campi del file: `creato_il`, `progetto`, `mese_di_riferimento`, `nota`, `conteggi`, e le tabelle
  `visits`, `day_notes`, `app_settings`, `visits_audit`, `share_links` (questi ultimi **senza la colonna `token`**).
- **[Dato]** **Non contiene** `job_offers`, `job_events`, `agent_requests`, `agent_log`, `visit_forms`, i file del bucket
  privato `moduli` né `import_keys`. Se il database andasse perso, offerte di lavoro, richieste dell'agente e
  archivio dei moduli controfirmati **non** si recuperano da questo backup. Per i moduli, resta la copia su Drive
  (colonna `drive_url`) quando è stata fatta; per il resto **[Inferenza]** servirebbe un backup dedicato.
- **[Non verificato]** Quali backup automatici offra il piano Supabase in uso: controlla in Supabase → Database → Backups
  prima di contare su un recupero a un punto nel tempo.

## 2. Cosa ripristina l'assistente e cosa no

`tools/backup_sql.py` (solo locale, nessuna rete) ricava da un backup lo SQL che **inserisce o aggiorna**
`visits`, `day_notes`, `app_settings`. **Non cancella mai nulla.**

| Tabella | Ripristino | Perché |
|---|---|---|
| `visits`, `day_notes`, `app_settings` | sì (inserisce/aggiorna) | dati dell'app |
| `visits_audit` | no | lo storico lo scrive solo il trigger: ogni inserimento genera nuove righe con autore «amministrazione SQL» |
| `share_links` | no | manca il token: i link vanno ricreati dall'app (Impostazioni → «🔗 Link sola lettura») |

Il proprietario (`user_id`) non viene preso dal file ma dall'unico account presente in `auth.users`.

## 3. Prima di cominciare (regola d'oro: non sovrascrivere senza una copia)

1. **[Tu]** Scegli il backup: l'ultimo mese **precedente** al problema. Un backup di novembre non contiene nulla di dicembre.
2. **[Tu]** Copia del file e dello stato attuale: dall'app, Riepilogo → «↓ Backup» (formato JSON dell'app, **diverso** da quello
   mensile). Se il database è raggiungibile, vale anche una copia delle tabelle dal pannello Supabase.
3. **[Tu/Claude]** Verifica il file (stampa solo conteggi, mai nomi o note):
   ```powershell
   py tools/backup_sql.py "G:\Il mio Drive\Diritti di visita – backup\NewCalendar_backup_2026-11.json"
   ```
   Se risponde «Backup NON valido», **non usarlo**: confronta i conteggi con `conteggi` nel file (file troncato o modificato).

## 4. Scenario A – dati cancellati o alterati per errore (database vivo)

1. Genera lo SQL **di prova** (finisce con `rollback`, non salva nulla):
   ```powershell
   py tools/backup_sql.py "<file di backup>" --sql --out "$env:TEMP\ripristino-prova.sql"
   ```
2. **[Tu]** Apri Supabase → SQL Editor, incolla il contenuto, esegui. Leggi l'ultima tabella dei conteggi: `visits` e
   `day_notes` devono essere **almeno** pari a `visits_nel_backup` e `day_notes_nel_backup`.
3. Se i numeri tornano, rigenera con `--commit` e rieseguilo:
   ```powershell
   py tools/backup_sql.py "<file di backup>" --sql --commit --out "$env:TEMP\ripristino.sql"
   ```
4. Apri l'app su un dispositivo, premi «⟳ Sincronizza ora» (Impostazioni): il database fa fede, i dispositivi si allineano. Controlla a mano
   un mese noto, poi vai alla sezione 6.
5. **Limiti**: un giorno cancellato per errore **dopo** la data del backup non torna da qui; un giorno segnato dopo il backup
   resta com'è (il ripristino non cancella). Righe in più da togliere: si fa a mano, una per volta, dopo una tua conferma.
6. Cancella i file `ripristino*.sql` appena finito (sezione 7).

## 5. Scenario B – progetto Supabase perso o da ricreare

1. **[Tu]** Crea un nuovo progetto Supabase in Europa (Zurigo, `eu-central-2`) e annota URL e *publishable key*.
2. **[Tu/Claude]** Crea **prima l'unico account** (e-mail e password tue, mai in chat né nei file), poi applica lo schema.
   Il trigger `un_solo_proprietario` rifiuta ogni registrazione quando esiste già un utente: se lo schema è già applicato,
   la registrazione va fatta prima di abilitarlo.
3. Applica nell'ordine: `supabase/schema.sql`, `supabase/lavoro.sql`, `supabase/moduli.sql`.
   **[Dato]** Le sezioni 3, 4 e 5 di `schema.sql` sono solo riassunti delle migrazioni `note_schema_ping`,
   `agente_richieste_e_registro`, `modulo_lavoro`: servono i testi completi delle migrazioni (dal vecchio progetto, se ancora
   leggibile, oppure da ricostruire). Senza di loro mancano `day_notes`, `agent_requests`, `agent_log`, la colonna `schedule` e `ping()`.
4. Crea il bucket **privato** `moduli` e ridistribuisci la funzione `archivio-import`.
5. Esegui il ripristino come nello scenario A (punti 1-3).
6. Aggiorna `cloud-config.js` (URL e publishable key del nuovo progetto), **alza la versione del service worker** in `sw.js`
   e pubblica.
7. Ricrea i link di sola lettura e reimporta i moduli dalla copia su Drive.
8. Offerte di lavoro, richieste e registro dell'agente: ripartono vuoti (non sono nel backup).

## 6. Dopo ogni ripristino: controlli

- `py tests/verifica_rls.py`: nessun accesso anonimo alle tabelle (parte anche a ogni push, vedi `.github/workflows/collaudo.yml`).
- **[Tu o Claude con accesso SQL di amministrazione]** esegui `supabase/verifica_rls.sql` nello SQL Editor: controlla RLS, privilegi
  e **scadenza e revoca dei link** con link di prova che vengono annullati (rollback). Il risultato compare come messaggio di errore
  che inizia con «VERIFICA RLS»: è voluto. Cerca righe «FALLITO».
- Nell'app: «🕘 Storico modifiche» (Impostazioni, sezione «☁️ Cloud e condivisione») deve mostrare i nuovi inserimenti come «amministrazione SQL»; riepilogo mensile coerente
  con il backup.

## 7. Privacy

- Il file `.sql` generato e il backup contengono nomi e giorni di visita dei figli: restano sul tuo PC, mai in git
  (`.gitignore` li esclude), mai in chat o e-mail, mai in cartelle Drive condivise. Cancella il `.sql` dopo l'uso.
- Nessuna chiave segreta nei file né in chat. L'assistente non usa la rete e non conosce password o chiavi.
- Claude esegue SQL sul database solo se Davide lo chiede in quella sessione e dopo la prova con rollback.

## 8. Controlli periodici consigliati

- A ogni modifica di schema o di permessi: `supabase/verifica_rls.sql`.
- Una volta all'anno: prova di ripristino dello scenario A (con `rollback`), per accertarsi che il backup più recente sia valido.
- Se `tests/verifica_rls.py` segnala «AVVISO», significa che ad `anon` è stato ridato un privilegio che il progetto aveva tolto
  (la RLS lo copre, ma è una difesa in meno): ripristina con `revoke all on public.<tabella> from anon;`.
