-- Final Project IPSD: DDL Supabase PostgreSQL
-- Aman dijalankan ulang (if not exists)

-- 1. Fact table: satu baris per event gempa
create table if not exists fact_earthquake (
  event_id text primary key,
  event_time_utc timestamptz not null,
  event_date date not null,
  event_hour int not null,
  day_of_week text not null,
  magnitude double precision not null,
  magnitude_category text not null,
  depth_km double precision not null,
  depth_category text not null,
  latitude double precision not null,
  longitude double precision not null,
  place text,
  region text,
  tsunami int,
  alert text,
  event_type text,
  significance int,
  updated_at timestamptz default now()
);

-- 2. Quarantine: record yang ditolak beserta alasannya, dicatat per run
create table if not exists quarantine_earthquake (
  id bigserial primary key,
  run_id text not null,
  event_id text,
  reject_reason text not null,
  raw_record jsonb,
  created_at timestamptz default now()
);

-- 3. Summary table
create table if not exists summary_magnitude (
  magnitude_category text primary key,
  event_count int, avg_magnitude double precision, max_magnitude double precision
);

create table if not exists summary_depth (
  depth_category text primary key,
  event_count int, avg_depth_km double precision, avg_magnitude double precision
);

create table if not exists summary_time (
  event_date date, event_hour int,
  event_count int, avg_magnitude double precision,
  primary key (event_date, event_hour)
);

create table if not exists summary_region (
  region text primary key,
  event_count int, max_magnitude double precision, tsunami_count int
);

-- 4. Audit eksekusi pipeline
create table if not exists pipeline_run_audit (
  run_id text primary key,
  window_start_utc timestamptz, window_end_utc timestamptz,
  raw_count int, clean_count int, rejected_count int,
  execution_duration_sec double precision,
  status text, created_at timestamptz default now()
);

-- 5. Index untuk filter waktu dan wilayah
create index if not exists idx_fact_time on fact_earthquake (event_time_utc);
create index if not exists idx_fact_region on fact_earthquake (region);

-- 6. Row Level Security: menutup akses lewat Data API publik
alter table fact_earthquake enable row level security;
alter table quarantine_earthquake enable row level security;
alter table summary_magnitude enable row level security;
alter table summary_depth enable row level security;
alter table summary_time enable row level security;
alter table summary_region enable row level security;
alter table pipeline_run_audit enable row level security;
