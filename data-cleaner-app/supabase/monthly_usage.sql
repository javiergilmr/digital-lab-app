-- Demo usage limit: files uploaded per user and month (resets on day 1).
-- Paste it once in Supabase → SQL Editor → New query → Run (after user_stats.sql).
-- It is safe to run again. The limit (10) lives in services/monthly_quota.py.

create table if not exists public.monthly_usage (
  user_id        uuid not null references auth.users (id) on delete cascade,
  month          date not null check (month = date_trunc('month', month)::date),
  files_uploaded integer not null default 0,
  updated_at     timestamptz not null default now(),
  primary key (user_id, month)
);

-- Each user can only read their own rows
alter table public.monthly_usage enable row level security;

drop policy if exists "Cada usuario ve su uso" on public.monthly_usage;
drop policy if exists "Users see their own usage" on public.monthly_usage;
create policy "Users see their own usage"
  on public.monthly_usage for select
  to authenticated
  using ((select auth.uid()) = user_id);

-- No insert/update policies: usage only goes up through this function and nobody can lower it.
-- Adds a file to the current month (UTC) only if there is room left; returns true if it added it.
create or replace function public.claim_monthly_file(max_files integer)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  this_month date := date_trunc('month', (now() at time zone 'utc'))::date;
  claimed    integer;
begin
  if auth.uid() is null then
    raise exception 'Not authenticated';
  end if;

  if max_files < 1 or max_files > 1000 then
    raise exception 'Limit out of range';
  end if;

  insert into public.monthly_usage as u (user_id, month, files_uploaded)
  values (auth.uid(), this_month, 1)
  on conflict (user_id, month) do update set
    files_uploaded = u.files_uploaded + 1,
    updated_at     = now()
  where u.files_uploaded < max_files
  returning files_uploaded into claimed;

  return claimed is not null;
end;
$$;

revoke all on function public.claim_monthly_file(integer) from public, anon;
grant execute on function public.claim_monthly_file(integer) to authenticated;
