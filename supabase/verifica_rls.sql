-- Verifica RLS, privilegi e link di condivisione (scadenza e revoca) di «diritti-visita».
--
-- SOLA VERIFICA: tutto gira in un unico blocco che termina SEMPRE con un'eccezione
-- intenzionale, quindi PostgreSQL annulla ogni modifica (anche i link di prova e i
-- contatori). Non crea utenti, non tocca visits, day_notes, app_settings, job_offers,
-- agent_requests né visit_forms. Non stampa righe di dati: solo esiti e conteggi.
--
-- Come eseguirlo: Supabase → SQL Editor (ruolo postgres), incolla tutto ed esegui.
-- Il risultato compare come messaggio di errore che inizia con «VERIFICA RLS»:
-- è voluto (è il modo per far annullare tutto). Cerca le righe «FALLITO».
-- Una persona o Claude con accesso di amministrazione SQL può eseguirlo; la procedura è
-- descritta in docs/ripristino-backup.md (sezione «Controlli periodici»).
do $verifica$
declare
  t text;
  v_uid uuid;
  v_ok uuid := gen_random_uuid();
  v_scaduto uuid := gen_random_uuid();
  v_revocato uuid := gen_random_uuid();
  v_righe bigint;
  v_n int;
  v_uso int;
  v_out jsonb;
  v_rep text := '';
  v_fail int := 0;
  v_tabelle text[] := array['visits','day_notes','app_settings','job_offers','agent_requests','visit_forms',
                            'visits_audit','share_links','job_events','agent_log','import_keys'];
begin
  -- ── 1) RLS attiva, nessun privilegio e nessuna policy per anon/public ─────────
  foreach t in array v_tabelle loop
    if to_regclass('public.' || t) is null then
      v_rep := v_rep || format('SALTATO   %s: tabella non presente%s', t, E'\n');
      continue;
    end if;
    if not (select relrowsecurity from pg_class where oid = to_regclass('public.' || t)) then
      v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   %s: RLS NON attiva%s', t, E'\n');
    else
      v_rep := v_rep || format('ok        %s: RLS attiva%s', t, E'\n');
    end if;
    if has_table_privilege('anon', 'public.' || t, 'select,insert,update,delete,truncate,references,trigger')
       or has_any_column_privilege('anon', 'public.' || t, 'select,insert,update,references') then
      v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   %s: anon ha privilegi sulla tabella o su una colonna%s', t, E'\n');
    else
      v_rep := v_rep || format('ok        %s: anon senza privilegi%s', t, E'\n');
    end if;
    select count(*) into v_n from pg_policies
     where schemaname = 'public' and tablename = t and (roles && array['anon','public']::name[]);
    if v_n > 0 then
      v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   %s: %s policy valide per anon/public%s', t, v_n, E'\n');
    end if;
    -- euristica (solo avviso): ogni policy dovrebbe legare le righe all'utente con auth.uid()
    select count(*) into v_n from pg_policies
     where schemaname = 'public' and tablename = t
       and coalesce(qual, '') not ilike '%auth.uid()%' and coalesce(with_check, '') not ilike '%auth.uid()%';
    if v_n > 0 then
      v_rep := v_rep || format('AVVISO    %s: %s policy senza auth.uid() nell''espressione (da rivedere a mano)%s', t, v_n, E'\n');
    end if;
  end loop;

  -- storico non modificabile dai client
  if has_table_privilege('authenticated', 'public.visits_audit', 'insert,update,delete,truncate') then
    v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   visits_audit: gli utenti autenticati possono scrivere lo storico\n';
  else
    v_rep := v_rep || E'ok        visits_audit: storico non modificabile dai client\n';
  end if;

  -- un solo account
  if exists (select 1 from pg_trigger where tgname = 'un_solo_proprietario' and not tgisinternal) then
    v_rep := v_rep || E'ok        trigger un_solo_proprietario presente\n';
  else
    v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   trigger un_solo_proprietario ASSENTE (chiunque potrebbe registrarsi)\n';
  end if;

  -- archivio moduli: bucket privato e nessuna policy per anon
  if exists (select 1 from storage.buckets where id = 'moduli' and public) then
    v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   bucket moduli PUBBLICO\n';
  else
    v_rep := v_rep || E'ok        bucket moduli non pubblico (o assente)\n';
  end if;
  select count(*) into v_n from pg_policies
   where schemaname = 'storage' and tablename = 'objects' and (roles && array['anon','public']::name[]);
  if v_n > 0 then
    v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   storage.objects: %s policy per anon/public%s', v_n, E'\n');
  else
    v_rep := v_rep || E'ok        storage.objects: nessuna policy per anon/public\n';
  end if;

  -- ── 2) comportamento reale come anon e come utente senza sessione ────────────
  select count(*) into v_righe from public.visits;       -- come amministratore: ci sono dati?
  set local role anon;
  begin
    perform count(*) from public.visits;
    reset role; v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   anon legge visits senza errore\n';
  exception when insufficient_privilege then
    reset role; v_rep := v_rep || E'ok        anon: lettura di visits negata (42501)\n';
  end;
  set local role authenticated;   -- senza claim «sub»: auth.uid() è null
  select count(*) into v_n from public.visits;
  reset role;
  if v_righe > 0 and v_n <> 0 then
    v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   utente autenticato senza identità vede righe di visits\n';
  else
    v_rep := v_rep || format('ok        utente senza identità vede %s righe su %s%s', v_n, v_righe, E'\n');
  end if;

  -- ── 3) link di condivisione: validità, scadenza, revoca, limite di durata ────
  select id into v_uid from auth.users order by created_at limit 1;
  if v_uid is null then
    v_rep := v_rep || E'SALTATO   link di condivisione: nessun proprietario nel database\n';
  else
    insert into public.share_links (token, user_id, label, expires_at, revoked_at) values
      (v_ok,       v_uid, 'verifica-valido',   now() + interval '1 day',    null),
      (v_scaduto,  v_uid, 'verifica-scaduto',  now() - interval '1 minute', null),
      (v_revocato, v_uid, 'verifica-revocato', now() + interval '1 day',    now());

    set local role anon;
    begin
      v_out := public.get_shared_calendar(v_ok);
      reset role;
      if (v_out -> 'visits') is not null and (v_out -> 'children') is not null then
        v_rep := v_rep || E'ok        link valido: apre il calendario\n';
      else
        v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   link valido: risposta senza calendario\n';
      end if;
    exception when others then
      reset role; v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   link valido rifiutato: %s%s', sqlerrm, E'\n');
    end;

    set local role anon;
    begin
      perform public.get_shared_calendar(v_scaduto);
      reset role; v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   link SCADUTO ancora apribile\n';
    exception when sqlstate '28000' then
      reset role; v_rep := v_rep || E'ok        link scaduto: rifiutato (28000)\n';
    when others then
      reset role; v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   link scaduto: errore inatteso %s%s', sqlerrm, E'\n');
    end;

    set local role anon;
    begin
      perform public.get_shared_calendar(v_revocato);
      reset role; v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   link REVOCATO ancora apribile\n';
    exception when sqlstate '28000' then
      reset role; v_rep := v_rep || E'ok        link revocato: rifiutato (28000)\n';
    when others then
      reset role; v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   link revocato: errore inatteso %s%s', sqlerrm, E'\n');
    end;

    -- il contatore sale solo per il link valido
    select use_count into v_uso from public.share_links where token = v_ok;
    select count(*) into v_n from public.share_links where token in (v_scaduto, v_revocato) and (use_count <> 0 or last_used_at is not null);
    if v_uso = 1 and v_n = 0 then
      v_rep := v_rep || E'ok        contatore aperture: solo il link valido\n';
    else
      v_fail := v_fail + 1; v_rep := v_rep || format('FALLITO   contatore aperture anomalo (valido=%s, altri toccati=%s)%s', v_uso, v_n, E'\n');
    end if;

    -- un link non può durare più di 366 giorni
    begin
      insert into public.share_links (user_id, label, expires_at) values (v_uid, 'verifica-troppo-lungo', now() + interval '400 days');
      v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   link oltre 366 giorni accettato\n';
    exception when check_violation then
      v_rep := v_rep || E'ok        link oltre 366 giorni rifiutato\n';
    end;

    -- un link scaduto o revocato non deve restare leggibile da anon in nessun altro modo
    set local role anon;
    begin
      perform count(*) from public.share_links;
      reset role; v_fail := v_fail + 1; v_rep := v_rep || E'FALLITO   anon legge share_links\n';
    exception when insufficient_privilege then
      reset role; v_rep := v_rep || E'ok        anon: share_links illeggibile (i token non si elencano)\n';
    end;
  end if;

  -- Eccezione finale: annulla tutto (link di prova e contatori compresi).
  raise exception E'VERIFICA RLS % — rollback intenzionale, nessuna modifica salvata.\n%\nEsito: % controlli falliti.',
    case when v_fail = 0 then 'SUPERATA' else 'NON SUPERATA' end, v_rep, v_fail;
end
$verifica$;
