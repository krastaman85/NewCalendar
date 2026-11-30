-- ═══════════ 5) modulo_lavoro – Bilanciere, fase 1 (applicata il 30.11.2026, migrazione «modulo_lavoro») ═══════════
-- Modulo «Lavoro»: offerte trovate dall'agente e stato delle candidature.
-- Regole:
--   • i dati restano nel progetto Supabase privato «diritti-visita» (Zurigo), RLS, un solo proprietario;
--   • nessun dato dei figli in queste tabelle;
--   • l'agente (attività programmate di Claude) inserisce e aggiorna con SQL di amministrazione;
--   • l'app può solo leggere e cambiare stato, motivo, data d'invio, risposta e note;
--   • ogni cambio di stato è registrato in job_events (storico non modificabile dai client).

create table if not exists public.job_offers (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references auth.users(id) on delete cascade,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  company         text not null check (char_length(company) between 1 and 200),
  title           text not null check (char_length(title) between 1 and 200),
  location        text check (char_length(location) <= 120),
  workload        text check (char_length(workload) <= 40),
  sector          text check (sector in ('lusso','vendita','servizio_clienti','logistica','altro')),
  source          text check (char_length(source) <= 120),
  url             text check (url ~ '^https://' and char_length(url) <= 1000),
  channel         text check (channel in ('email','portale','agenzia','spontanea')),
  contact_email   text check (char_length(contact_email) <= 200),
  posted_on       date,
  start_on        date,
  score           smallint check (score between 0 and 100),
  score_reason    text check (char_length(score_reason) <= 600),
  keywords        text[] not null default '{}',
  missing         text[] not null default '{}',
  summary         text check (char_length(summary) <= 1500),
  status          text not null default 'nuova' check (status in (
                    'nuova','piu_tardi','scartata','da_preparare','pronta','inviata',
                    'risposta','colloquio','offerta','rifiutata','nessuna_risposta')),
  decision_reason text check (char_length(decision_reason) <= 300),
  letter_url      text check (letter_url ~ '^https://'),
  cv_url          text check (cv_url ~ '^https://'),
  draft_url       text check (draft_url ~ '^https://'),
  portal_text     text check (char_length(portal_text) <= 8000),
  sent_on         date,
  response        text check (char_length(response) <= 1000),
  notes           text check (char_length(notes) <= 1000),
  sheet_row       integer,
  unique (user_id, url)
);

create index if not exists job_offers_user_status_idx on public.job_offers (user_id, status, score desc);

create table if not exists public.job_events (
  id          bigint generated always as identity primary key,
  offer_id    uuid not null references public.job_offers(id) on delete cascade,
  user_id     uuid not null references auth.users(id) on delete cascade,
  at          timestamptz not null default now(),
  actor       text not null check (actor in ('app','agente')),
  old_status  text,
  new_status  text,
  note        text check (char_length(note) <= 300)
);

create index if not exists job_events_offer_idx on public.job_events (offer_id);
create index if not exists job_events_user_idx on public.job_events (user_id);

alter table public.job_offers enable row level security;
alter table public.job_events enable row level security;

-- Lettura: solo il proprietario.
drop policy if exists job_offers_select on public.job_offers;
create policy job_offers_select on public.job_offers
  for select to authenticated using (user_id = (select auth.uid()));
drop policy if exists job_offers_update on public.job_offers;
create policy job_offers_update on public.job_offers
  for update to authenticated using (user_id = (select auth.uid())) with check (user_id = (select auth.uid()));
drop policy if exists job_events_select on public.job_events;
create policy job_events_select on public.job_events
  for select to authenticated using (user_id = (select auth.uid()));

-- Privilegi: dai client nessun insert/delete; update solo sulle colonne decise da Davide.
revoke all on public.job_offers from anon, authenticated;
revoke all on public.job_events from anon, authenticated;
grant select on public.job_offers to authenticated;
grant update (status, decision_reason, sent_on, response, notes) on public.job_offers to authenticated;
grant select on public.job_events to authenticated;

-- updated_at + storico dei cambi di stato
create or replace function public.job_offers_touch()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  new.updated_at := now();
  if tg_op = 'UPDATE' and new.status is distinct from old.status then
    insert into public.job_events (offer_id, user_id, actor, old_status, new_status, note)
    values (new.id, new.user_id,
            case when auth.uid() is null then 'agente' else 'app' end,
            old.status, new.status, left(coalesce(new.decision_reason, new.response), 300));
  end if;
  return new;
end $$;
revoke all on function public.job_offers_touch() from public, anon, authenticated;

drop trigger if exists job_offers_touch_trg on public.job_offers;
create trigger job_offers_touch_trg before update on public.job_offers
  for each row execute function public.job_offers_touch();

create or replace function public.job_offers_created()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.job_events (offer_id, user_id, actor, old_status, new_status, note)
  values (new.id, new.user_id, case when auth.uid() is null then 'agente' else 'app' end, null, new.status, 'offerta registrata');
  return null;
end $$;
revoke all on function public.job_offers_created() from public, anon, authenticated;

drop trigger if exists job_offers_created_trg on public.job_offers;
create trigger job_offers_created_trg after insert on public.job_offers
  for each row execute function public.job_offers_created();
