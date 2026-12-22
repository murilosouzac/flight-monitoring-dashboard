-- =============================================================================
-- 001_melhorias.sql — rode UMA vez no SQL Editor do Supabase, ANTES de publicar
-- os scripts novos (eles dependem das colunas e do índice único criados aqui).
-- É idempotente: pode ser executado de novo sem efeitos colaterais.
-- =============================================================================

-- 1) Colunas novas -------------------------------------------------------------
alter table public.voos
  add column if not exists atualizado_em timestamptz not null default now();

alter table public.historico_vra
  add column if not exists partida_prevista timestamptz,
  add column if not exists chegada_prevista timestamptz;

-- 2) historico_vra: nova chave única (inclui o horário previsto) -----------------
-- Evita que dois voos com o mesmo número, rota e dia (ex.: ida e volta de um
-- shuttle) se sobrescrevam. Primeiro removemos as unicidades antigas, seja qual
-- for o nome delas.
do $$
declare r record;
begin
  for r in
    select conname from pg_constraint
    where conrelid = 'public.historico_vra'::regclass and contype = 'u'
  loop
    execute format('alter table public.historico_vra drop constraint %I', r.conname);
  end loop;

  for r in
    select i.indexrelid::regclass as idx from pg_index i
    where i.indrelid = 'public.historico_vra'::regclass
      and i.indisunique and not i.indisprimary
      and i.indexrelid::regclass::text <> 'historico_vra_chave_uq'
  loop
    execute format('drop index %s', r.idx);
  end loop;
end $$;

create unique index if not exists historico_vra_chave_uq
  on public.historico_vra
  (ano_mes, icao_empresa, nr_voo, icao_origem, icao_destino, dt_referencia, partida_prevista)
  nulls not distinct;

-- ATENÇÃO: as linhas já importadas não têm partida_prevista e o número do voo
-- passou a ser normalizado (sem zeros à esquerda). Reimportar sem limpar duplicaria
-- os meses antigos. Recomendado: esvaziar e reimportar cada mês pelo workflow
-- "Importar Histórico ANAC/VRA" (campo ano_mes). Descomente para esvaziar:
-- truncate table public.historico_vra;

-- IMPORTANTE para a primeira execução com dados antigos:
-- 1) Os números de voo antigos estão com zeros à esquerda ('0100') e os novos não ('100').
--    Sem isto o upsert falha com "ON CONFLICT DO UPDATE command cannot affect row a
--    second time" no mês reimportado e não atualiza o que já está lá. '0000' vira '0'.
update public.historico_vra
   set nr_voo = ltrim(nr_voo, '0')
 where nr_voo ~ '^0';
update public.historico_vra set nr_voo = '0' where nr_voo = '';

-- 3) Índices para as consultas do dashboard ------------------------------------------
create index if not exists voos_data_origem_idx   on public.voos (data_referencia, icao_origem);
create index if not exists voos_data_destino_idx  on public.voos (data_referencia, icao_destino);
create index if not exists historico_vra_mes_origem_idx  on public.historico_vra (ano_mes, icao_origem);
create index if not exists historico_vra_mes_destino_idx on public.historico_vra (ano_mes, icao_destino);
create index if not exists execucoes_iniciado_idx on public.execucoes (iniciado_em desc);

-- 4) Histórico de mudanças de horário (o pipeline roda 4x/dia; o upsert sobrescreve) ---
create table if not exists public.voos_mudancas (
  id               bigint generated always as identity primary key,
  voo_id           bigint not null references public.voos(id) on delete cascade,
  data_referencia  date   not null,
  campo            text   not null,
  valor_anterior   text,
  valor_novo       text,
  detectado_em     timestamptz not null default now()
);
create index if not exists voos_mudancas_voo_idx  on public.voos_mudancas (voo_id);
create index if not exists voos_mudancas_data_idx on public.voos_mudancas (data_referencia);

create or replace function public.registrar_mudanca_voo()
returns trigger language plpgsql as $$
begin
  if new.partida_iso is distinct from old.partida_iso then
    insert into public.voos_mudancas (voo_id, data_referencia, campo, valor_anterior, valor_novo)
    values (new.id, new.data_referencia, 'partida_iso', old.partida_iso::text, new.partida_iso::text);
  end if;
  if new.chegada_iso is distinct from old.chegada_iso then
    insert into public.voos_mudancas (voo_id, data_referencia, campo, valor_anterior, valor_novo)
    values (new.id, new.data_referencia, 'chegada_iso', old.chegada_iso::text, new.chegada_iso::text);
  end if;
  if new.equipamento is distinct from old.equipamento then
    insert into public.voos_mudancas (voo_id, data_referencia, campo, valor_anterior, valor_novo)
    values (new.id, new.data_referencia, 'equipamento', old.equipamento, new.equipamento);
  end if;
  return new;
end $$;

drop trigger if exists trg_voos_mudancas on public.voos;
create trigger trg_voos_mudancas
  after update on public.voos
  for each row execute function public.registrar_mudanca_voo();

-- 5) RLS: o navegador usa a chave pública (anon) e só pode LER ----------------------
-- A service_role key (usada nos workflows) ignora RLS, então a escrita continua funcionando.
do $$
declare t text;
begin
  foreach t in array array['voos','aeroportos','execucoes','historico_vra','voos_mudancas']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists leitura_publica on public.%I', t);
    execute format(
      'create policy leitura_publica on public.%I for select to anon, authenticated using (true)', t);
  end loop;
end $$;

-- 6) Estatísticas do histórico calculadas no banco ------------------------------------
-- Substitui o cálculo no navegador, que só enxergava as primeiras 1000 linhas.
-- Partidas: voos que SAEM do aeroporto (atraso_partida).
-- Chegadas: voos que CHEGAM ao aeroporto (atraso_chegada).
-- Pontual = atraso de até 15 minutos (critério usual de pontualidade no setor).
create or replace function public.historico_stats(p_icao text, p_ano_mes text)
returns table (
  total            bigint,
  realizados       bigint,
  cancelados       bigint,
  partidas_medidas bigint,
  partidas_pontuais bigint,
  partida_media    numeric,
  partida_mediana  numeric,
  partida_p90      numeric,
  chegadas_medidas bigint,
  chegadas_pontuais bigint,
  chegada_media    numeric,
  chegada_mediana  numeric,
  chegada_p90      numeric
)
language sql stable as $$
  select
    count(*),
    count(*) filter (where situacao like '%realiz%'),
    count(*) filter (where situacao like '%cancel%'),

    count(*) filter (where icao_origem = p_icao and situacao like '%realiz%' and atraso_partida is not null),
    count(*) filter (where icao_origem = p_icao and situacao like '%realiz%' and atraso_partida <= 15),
    round((avg(atraso_partida) filter (where icao_origem = p_icao and situacao like '%realiz%'))::numeric, 1),
    round((percentile_cont(0.5) within group (order by atraso_partida)
           filter (where icao_origem = p_icao and situacao like '%realiz%'))::numeric, 1),
    round((percentile_cont(0.9) within group (order by atraso_partida)
           filter (where icao_origem = p_icao and situacao like '%realiz%'))::numeric, 1),

    count(*) filter (where icao_destino = p_icao and situacao like '%realiz%' and atraso_chegada is not null),
    count(*) filter (where icao_destino = p_icao and situacao like '%realiz%' and atraso_chegada <= 15),
    round((avg(atraso_chegada) filter (where icao_destino = p_icao and situacao like '%realiz%'))::numeric, 1),
    round((percentile_cont(0.5) within group (order by atraso_chegada)
           filter (where icao_destino = p_icao and situacao like '%realiz%'))::numeric, 1),
    round((percentile_cont(0.9) within group (order by atraso_chegada)
           filter (where icao_destino = p_icao and situacao like '%realiz%'))::numeric, 1)
  from public.historico_vra
  where ano_mes = p_ano_mes
    and (icao_origem = p_icao or icao_destino = p_icao);
$$;

-- Funções nascem com EXECUTE para PUBLIC. Sem isto qualquer um chamaria a função pelo
-- PostgREST mesmo com RLS ligado nas tabelas (função não passa por RLS).
revoke execute on function public.historico_stats(text, text) from public, anon, authenticated;
grant execute on function public.historico_stats(text, text) to anon, authenticated, service_role;

-- 7) Escrita: só a service_role (usada nos workflows). O anon fica só com SELECT.
-- Sem estes revokes o anon recebe INSERT/UPDATE/DELETE/TRUNCATE dos privilégios padrão
-- do Supabase (a RLS bloqueia, mas o certo é não ter o privilégio).
do $$
declare t text;
begin
  foreach t in array array['voos','aeroportos','execucoes','historico_vra','voos_mudancas']
  loop
    execute format(
      'revoke insert, update, delete, truncate, references, trigger on public.%I from anon', t);
  end loop;
end $$;
