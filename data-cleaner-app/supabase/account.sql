-- Delete the account from "My dashboard".
-- Paste it once in Supabase → SQL Editor → New query → Run (after reports.sql). It is safe to run again.

-- Each user can delete their own PDFs from the "reports" bucket
-- (the old Spanish-named policy is dropped so reruns on an existing database leave no duplicates)
drop policy if exists "Cada usuario borra sus PDF" on storage.objects;
drop policy if exists "Users delete their own PDFs" on storage.objects;
create policy "Users delete their own PDFs"
  on storage.objects for delete
  to authenticated
  using (
    bucket_id = 'reports'
    and (storage.foldername(name))[1] = (select auth.uid())::text
  );

-- Deletes the calling user. Their user_stats and reports rows are deleted automatically (on delete cascade).
-- The app deletes their PDFs beforehand with the Storage API, the only allowed way to delete files.
create or replace function public.delete_my_account()
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  if auth.uid() is null then
    raise exception 'Not authenticated';
  end if;

  delete from auth.users where id = auth.uid();
end;
$$;

revoke all on function public.delete_my_account() from public, anon;
grant execute on function public.delete_my_account() to authenticated;
