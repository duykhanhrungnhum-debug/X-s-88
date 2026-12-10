-- Xoso88 live polling: every minute during the draw window (16:00-20:59 Asia/Ho_Chi_Minh).
-- The single collector is protected by claim_xoso88_collector's 35-second minimum interval
-- and a 180-second lease in the deployed xoso88-collector Edge Function.
do $$
declare
  v_job_id bigint;
begin
  select jobid
    into v_job_id
  from cron.job
  where command = 'select private.enqueue_xoso88_failover();'
  order by jobid desc
  limit 1;

  if v_job_id is null then
    raise exception 'Xoso88 cron job was not found; refusing to create a duplicate job';
  end if;

  perform cron.alter_job(
    job_id := v_job_id,
    schedule := '* 9-13 * * *'
  );
end;
$$;
