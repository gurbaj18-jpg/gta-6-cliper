-- GTA Clipper: video_jobs schema. Safe to re-run.

create table if not exists public.video_jobs (
    id uuid primary key default gen_random_uuid(),
    user_id uuid references auth.users (id) on delete cascade,
    status text not null default 'queued',
    video_url text,
    theme_prompt text,
    transcript text,
    peak_sec double precision,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- Shorts / Reels metadata (upgrade for existing databases)
alter table public.video_jobs add column if not exists thumbnail_url text;
alter table public.video_jobs add column if not exists yt_title text;
alter table public.video_jobs add column if not exists yt_description text;
alter table public.video_jobs add column if not exists ig_caption text;
alter table public.video_jobs add column if not exists hashtags text[];

create index if not exists video_jobs_user_created_idx
    on public.video_jobs (user_id, created_at desc);

alter table public.video_jobs enable row level security;

drop policy if exists "Users read own jobs" on public.video_jobs;
create policy "Users read own jobs"
    on public.video_jobs for select
    using (auth.uid() = user_id);
