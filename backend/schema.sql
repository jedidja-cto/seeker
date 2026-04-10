create extension if not exists pgcrypto;

create table if not exists public.profiles (
    id uuid primary key,
    full_name text not null,
    user_persona_yaml text not null,
    target_buckets text[] not null default '{}'
);

create table if not exists public.job_leads (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.profiles(id) on delete cascade,
    source text not null,
    title text not null,
    company text not null,
    description text not null,
    url text,
    location text,
    status text not null default 'new',
    tailored_cv text,
    salary_text text,
    region text,
    raw_payload jsonb not null default '{}'::jsonb,
    posted_at timestamptz,
    created_at timestamptz not null default timezone('utc', now()),
    final_pdf_url text
);

create table if not exists public.market_insights (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references public.profiles(id) on delete cascade,
    insight_type text not null,
    title text not null,
    content jsonb not null default '{}'::jsonb,
    source_job_url text,
    region text,
    created_at timestamptz not null default timezone('utc', now())
);

create index if not exists idx_job_leads_user_created_at on public.job_leads (user_id, created_at desc);
create index if not exists idx_job_leads_user_url on public.job_leads (user_id, url);
create index if not exists idx_market_insights_user_created_at on public.market_insights (user_id, created_at desc);

alter table public.profiles enable row level security;
alter table public.job_leads enable row level security;
alter table public.market_insights enable row level security;

comment on table public.profiles is 'User-owned profile records. Intended for authenticated policies on id.';
comment on table public.job_leads is 'User-scoped job leads. The user_id foreign key preserves per-user privacy boundaries.';
comment on table public.market_insights is 'User-scoped market intelligence signals extracted from job descriptions.';
