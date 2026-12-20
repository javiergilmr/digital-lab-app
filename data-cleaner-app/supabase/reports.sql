-- Report history and saved PDFs ("My dashboard").
-- Paste it once in Supabase → SQL Editor → New query → Run. It is safe to run again.

-- =========================
-- History: one row per processed file
-- =========================
create table if not exists public.reports (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null default auth.uid() references auth.users (id) on delete cascade,
  created_at    timestamptz not null default now(),
  report_name   text not null default '',
  file_name     text not null default '',
  rows_initial  integer not null default 0,
  rows_final    integer not null default 0,
  rows_fixed    integer not null default 0,
  rows_removed  integer not null default 0,
  total_sold    numeric(14, 2) not null default 0,
  total_profit  numeric(14, 2),
  margin_pct    numeric(7, 2),
  pdf_path      text
);

create index if not exists reports_user_created_idx on public.reports (user_id, created_at desc);

-- Each user can only read and add their own reports
alter table public.reports enable row level security;

drop policy if exists "Cada usuario ve sus informes" on public.reports;
drop policy if exists "Users see their own reports" on public.reports;
create policy "Users see their own reports"
  on public.reports for select
  to authenticated
  using ((select auth.uid()) = user_id);

drop policy if exists "Cada usuario agrega sus informes" on public.reports;
drop policy if exists "Users add their own reports" on public.reports;
create policy "Users add their own reports"
  on public.reports for insert
  to authenticated
  with check ((select auth.uid()) = user_id);

-- =========================
-- PDFs: private bucket, one folder per user (reports/<user_id>/<id>.pdf)
-- =========================
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('reports', 'reports', false, 5242880, array['application/pdf'])
on conflict (id) do nothing;

drop policy if exists "Cada usuario sube sus PDF" on storage.objects;
drop policy if exists "Users upload their own PDFs" on storage.objects;
create policy "Users upload their own PDFs"
  on storage.objects for insert
  to authenticated
  with check (
    bucket_id = 'reports'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

drop policy if exists "Cada usuario lee sus PDF" on storage.objects;
drop policy if exists "Users read their own PDFs" on storage.objects;
create policy "Users read their own PDFs"
  on storage.objects for select
  to authenticated
  using (
    bucket_id = 'reports'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );
