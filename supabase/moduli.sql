-- ══════════════════════════════════════════════════════════════════
-- Bilanciere – archivio dei moduli controfirmati (migrazione "archivio_moduli")
-- I file stanno nel bucket privato "moduli" (Zurigo), percorso <user_id>/<anno-mese>/<file>.
-- Solo il proprietario li vede, carica e cancella. L'importazione iniziale
-- passa dalla funzione "archivio-import" con una chiave monouso (solo l'hash è nel DB).
-- ══════════════════════════════════════════════════════════════════
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('moduli', 'moduli', false, 15728640,
        array['application/pdf','image/jpeg','image/png','image/heic','image/webp'])
on conflict (id) do nothing;

create table if not exists public.visit_forms (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null references auth.users(id) on delete cascade,
  created_at   timestamptz not null default now(),
  month        date not null check (extract(day from month) = 1),
  child        text not null check (child in ('Kyan Diasio','Meryl Diasio','Entrambi')),
  status       text not null default 'inviato' check (status in ('controfirmato','inviato')),
  page         smallint not null default 1 check (page between 1 and 9),
  storage_path text not null unique,
  filename     text not null,
  mime         text not null,
  size_bytes   integer,
  sent_on      date,
  sent_to      text,
  source       text not null default 'app' check (source in ('bluewin','drive','app','chat')),
  drive_url    text check (drive_url is null or drive_url ~ '^https://'),
  note         text
);
create index if not exists visit_forms_user_month_idx on public.visit_forms (user_id, month desc);

alter table public.visit_forms enable row level security;
drop policy if exists visit_forms_select on public.visit_forms;
create policy visit_forms_select on public.visit_forms for select to authenticated using (user_id = (select auth.uid()));
drop policy if exists visit_forms_insert on public.visit_forms;
create policy visit_forms_insert on public.visit_forms for insert to authenticated with check (user_id = (select auth.uid()));
drop policy if exists visit_forms_update on public.visit_forms;
create policy visit_forms_update on public.visit_forms for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
drop policy if exists visit_forms_delete on public.visit_forms;
create policy visit_forms_delete on public.visit_forms for delete to authenticated using (user_id = (select auth.uid()));
revoke all on public.visit_forms from anon, authenticated;
grant select, insert, delete on public.visit_forms to authenticated;
grant update (status, sent_on, sent_to, drive_url, note) on public.visit_forms to authenticated;

-- Storage: solo la propria cartella
drop policy if exists moduli_select on storage.objects;
create policy moduli_select on storage.objects for select to authenticated
  using (bucket_id = 'moduli' and (storage.foldername(name))[1] = (select auth.uid())::text);
drop policy if exists moduli_insert on storage.objects;
create policy moduli_insert on storage.objects for insert to authenticated
  with check (bucket_id = 'moduli' and (storage.foldername(name))[1] = (select auth.uid())::text);
drop policy if exists moduli_delete on storage.objects;
create policy moduli_delete on storage.objects for delete to authenticated
  using (bucket_id = 'moduli' and (storage.foldername(name))[1] = (select auth.uid())::text);

-- Chiavi monouso per l'importazione (nessun accesso dai client)
create table if not exists public.import_keys (
  key_hash   text primary key,
  expires_at timestamptz not null,
  created_at timestamptz not null default now()
);
alter table public.import_keys enable row level security;
revoke all on public.import_keys from anon, authenticated;

-- Annunci: stato "scaduta" e controllo della pagina; richiesta di bozza dall'app
alter table public.job_offers drop constraint if exists job_offers_status_check;
alter table public.job_offers add constraint job_offers_status_check check (status in
  ('nuova','piu_tardi','scartata','da_preparare','pronta','inviata','risposta','colloquio','offerta','rifiutata','nessuna_risposta','scaduta'));
alter table public.job_offers add column if not exists last_checked timestamptz;
alter table public.job_offers add column if not exists check_note text;
alter table public.job_offers add column if not exists want_draft boolean not null default false;
grant update (want_draft) on public.job_offers to authenticated;

-- Ok all'invio dall'app (03.12.2026): l'agente invia la candidatura sul portale alla prossima esecuzione sul PC
alter table public.job_offers add column if not exists want_send boolean not null default false;
alter table public.job_offers add column if not exists want_send_at timestamptz;
grant update (want_send, want_send_at) on public.job_offers to authenticated;
