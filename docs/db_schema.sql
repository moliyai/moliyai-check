-- Automated Onboarding System — схема БД (PostgreSQL 16), черновик на согласование.
-- В реализации таблицы создаются Django-миграциями; этот файл — эталон структуры.
-- i18n-тексты хранятся как jsonb: {"ru": "...", "uz_lat": "...", "uz_cyr": "..."}.

CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- gen_random_uuid()

-- =============================================================================
-- 1. Организации, филиалы, пользователи
-- =============================================================================

-- Клиент платформы: банк, МФО, BNPL. У него свои филиалы, пользователи и один набор стоп-факторов.
CREATE TABLE organizations (
    id               bigserial PRIMARY KEY,
    code             varchar(64) NOT NULL UNIQUE,       -- 'ipak-bank'
    name             varchar(255) NOT NULL,
    type             text    NOT NULL DEFAULT 'bank' CHECK (type IN ('bank', 'mfo', 'bnpl', 'other')),
    contract_number  varchar(64) NOT NULL DEFAULT '',
    contract_date    date,
    require_review   boolean NOT NULL DEFAULT false,    -- публикацию стоп-факторов подтверждает другой admin
    channels         text[]  NOT NULL DEFAULT '{portal,api}',
    check_modes      text[]  NOT NULL DEFAULT '{katm_upload,katm_loader,mib_only}'
                     CHECK (check_modes <@ ARRAY['katm_upload','katm_loader','mib_only']::text[]
                            AND cardinality(check_modes) > 0),
    is_active        boolean NOT NULL DEFAULT true,     -- выключенная организация: пользователи и API не работают
    created_by       integer REFERENCES auth_user(id),
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE branches (
    id               bigserial PRIMARY KEY,
    organization_id  bigint  NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    title            varchar(255) NOT NULL,
    is_active        boolean NOT NULL DEFAULT true,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (organization_id, title)
);

-- Пользователи — таблица Django auth_user; роль, организация и филиал здесь.
-- su — платформа (без организации); admin — стоп-факторы, филиалы, пользователи организации;
-- moderator — проверки клиентов в своём филиале; auditor — только журнал действий организации.
CREATE TABLE user_profiles (
    user_id          integer PRIMARY KEY REFERENCES auth_user(id) ON DELETE CASCADE,
    organization_id  bigint  REFERENCES organizations(id) ON DELETE CASCADE,
    branch_id        bigint  REFERENCES branches(id) ON DELETE SET NULL,
    role             text    NOT NULL DEFAULT 'moderator' CHECK (role IN ('su', 'admin', 'moderator', 'auditor')),
    language         text    NOT NULL DEFAULT 'uz_lat' CHECK (language IN ('ru', 'uz_lat', 'uz_cyr')),
    CHECK ((role = 'su' AND organization_id IS NULL) OR (role <> 'su' AND organization_id IS NOT NULL))
);

-- Ключи систем заявок организации (выпускает admin на странице «Команда»)
CREATE TABLE api_clients (
    id               bigserial PRIMARY KEY,
    organization_id  bigint  NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name             varchar(255) NOT NULL,
    key_prefix       varchar(8)  NOT NULL,
    key_hash         varchar(128) NOT NULL UNIQUE,     -- sha256 ключа, сам ключ не храним
    is_active        boolean NOT NULL DEFAULT true,
    created_at       timestamptz NOT NULL DEFAULT now(),
    last_used_at     timestamptz
);

-- =============================================================================
-- 2. Конфигурация стоп-факторов (всё версионируется, одна опубликованная версия на организацию)
-- =============================================================================

CREATE TABLE ruleset_versions (
    id            bigserial PRIMARY KEY,
    organization_id bigint NOT NULL REFERENCES organizations(id),
    number        integer NOT NULL,
    status        text    NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft', 'pending_review', 'published', 'archived')),
    based_on_id   bigint  REFERENCES ruleset_versions(id), -- может быть версией другой организации (копирование)
    comment       text,
    review_comment text,                           -- причина отклонения при require_review
    created_by    integer REFERENCES auth_user(id),
    created_at    timestamptz NOT NULL DEFAULT now(),
    submitted_by  integer REFERENCES auth_user(id),
    submitted_at  timestamptz,
    published_by  integer REFERENCES auth_user(id),   -- при require_review != submitted_by (проверка в приложении)
    published_at  timestamptz,
    UNIQUE (organization_id, number)
);
-- Ровно одна опубликованная версия на организацию
CREATE UNIQUE INDEX ruleset_one_published ON ruleset_versions (organization_id) WHERE status = 'published';

-- Каталог метрик. Заполняется из кода при деплое (реестр функций), админ только читает.
CREATE TABLE metric_definitions (
    code           text PRIMARY KEY,               -- 'katm.max_overdue_days'
    source         text NOT NULL
                   CHECK (source IN ('katm', 'mib', 'application', 'own_history', 'results')),
    required_sources text[] NOT NULL DEFAULT '{}', -- {'mib_debt'} / {'katm'}
    name           jsonb NOT NULL,
    description    jsonb,
    value_type     text NOT NULL CHECK (value_type IN ('number', 'money', 'days', 'bool', 'string', 'date', 'list')),
    params_schema  jsonb NOT NULL DEFAULT '{}',    -- JSON Schema параметров, по нему строится форма
    is_deprecated  boolean NOT NULL DEFAULT false,
    synced_at      timestamptz NOT NULL DEFAULT now()
);

-- Параметры версии: BRV_AMOUNT, KATM_REPORT_VALID_DAYS, RETAIL_MAX_AMOUNT ...
-- FILE_RETENTION_DAYS=30 — общая настройка системы (env), не версии организации.
CREATE TABLE ruleset_parameters (
    id           bigserial PRIMARY KEY,
    version_id   bigint NOT NULL REFERENCES ruleset_versions(id) ON DELETE CASCADE,
    key          text   NOT NULL,
    value        jsonb  NOT NULL,
    value_type   text   NOT NULL CHECK (value_type IN ('number', 'money', 'days', 'bool', 'string', 'list')),
    description  text,
    UNIQUE (version_id, key)
);

-- Справочники: retailers, own_creditors, mib_debt_categories, secured_credit_types, retail_contract_types
CREATE TABLE dictionaries (
    id           bigserial PRIMARY KEY,
    version_id   bigint NOT NULL REFERENCES ruleset_versions(id) ON DELETE CASCADE,
    code         text   NOT NULL,
    name         jsonb  NOT NULL,
    match_mode   text   NOT NULL DEFAULT 'exact'
                 CHECK (match_mode IN ('exact', 'contains', 'icontains', 'regex')),
    UNIQUE (version_id, code)
);

CREATE TABLE dictionary_items (
    id             bigserial PRIMARY KEY,
    dictionary_id  bigint NOT NULL REFERENCES dictionaries(id) ON DELETE CASCADE,
    value          text   NOT NULL,                -- 'Alif Moliya(20038)' / 'Қарз ундириш'
    label          text,
    attrs          jsonb  NOT NULL DEFAULT '{}',   -- {"group": "court"} для категорий МИБ
    UNIQUE (dictionary_id, value)
);

-- Какие источники вызывать и что делать при сбое. Каждый запрос МИБ включается/выключается здесь,
-- все три выключены = МИБ для организации не проверяется.
CREATE TABLE source_policies (
    id           bigserial PRIMARY KEY,
    version_id   bigint  NOT NULL REFERENCES ruleset_versions(id) ON DELETE CASCADE,
    source       text    NOT NULL
                 CHECK (source IN ('mib_debt', 'mib_fly_limit', 'mib_loan_history', 'katm_loader', 'katm_upload')),
    is_enabled   boolean NOT NULL DEFAULT true,
    on_failure   text    NOT NULL DEFAULT 'manual'
                 CHECK (on_failure IN ('manual', 'skip', 'reject', 'error')),
    timeout_ms   integer NOT NULL DEFAULT 10000,
    retries      smallint NOT NULL DEFAULT 0,
    order_no     smallint NOT NULL DEFAULT 0,
    settings     jsonb   NOT NULL DEFAULT '{}',    -- {"depends_on": "mib_debt"}, {"report_id": 177}
    UNIQUE (version_id, source)
);

-- Стоп-фактор
CREATE TABLE rules (
    id               bigserial PRIMARY KEY,
    version_id       bigint  NOT NULL REFERENCES ruleset_versions(id) ON DELETE CASCADE,
    code             text    NOT NULL,             -- 'S-6'
    title            jsonb   NOT NULL,
    description      jsonb,
    level            smallint CHECK (level IN (1, 2)),
    tags             text[]  NOT NULL DEFAULT '{}',-- {'hard'} — используется в вердиктах
    is_enabled       boolean NOT NULL DEFAULT true,
    eval_order       integer NOT NULL DEFAULT 0,
    applies_to       jsonb   NOT NULL DEFAULT '{}',-- {"client_types": ["old"], "channels": ["api"], "check_modes": ["mib_only"]}
    metric_code      text    REFERENCES metric_definitions(code),
    metric_params    jsonb   NOT NULL DEFAULT '{}',
    threshold_cases  jsonb   NOT NULL DEFAULT '[]',-- [{"when": <cond>, "value": 5000000}]
    threshold_default jsonb,
    outcomes         jsonb   NOT NULL DEFAULT '[]',-- [{"when": <cond>, "result": "reject", "note": {...}}]
    default_result   text    NOT NULL DEFAULT 'pass'  CHECK (default_result IN ('pass', 'reject', 'manual')),
    on_missing       text    NOT NULL DEFAULT 'manual' CHECK (on_missing IN ('pass', 'reject', 'manual', 'skip')),
    short_circuit    boolean NOT NULL DEFAULT false,
    display          jsonb   NOT NULL DEFAULT '{}',-- {"format": "money", "threshold": {...}}
    updated_by       integer REFERENCES auth_user(id),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (version_id, code)
);

CREATE TABLE rule_exceptions (
    id            bigserial PRIMARY KEY,
    version_id    bigint  NOT NULL REFERENCES ruleset_versions(id) ON DELETE CASCADE,
    code          text    NOT NULL,                -- 'I-6', 'C-1'
    title         jsonb   NOT NULL,
    is_enabled    boolean NOT NULL DEFAULT true,
    phase         text    NOT NULL DEFAULT 'rule' CHECK (phase IN ('rule', 'post')),
    priority      integer NOT NULL DEFAULT 0,
    target        jsonb   NOT NULL,                -- {"rule_codes": ["S-6"]} | {"levels": [2]}
    from_results  text[]  NOT NULL DEFAULT '{reject}',
    condition     jsonb   NOT NULL,
    to_result     text    NOT NULL DEFAULT 'exception' CHECK (to_result IN ('exception', 'pass', 'manual')),
    annotation    jsonb,                           -- текст, который дописывается к значению фактора
    updated_by    integer REFERENCES auth_user(id),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (version_id, code)
);

CREATE TABLE verdict_policies (
    id           bigserial PRIMARY KEY,
    version_id   bigint  NOT NULL REFERENCES ruleset_versions(id) ON DELETE CASCADE,
    priority     integer NOT NULL,                 -- первое совпадение по возрастанию
    code         text    NOT NULL,                 -- внутренний код
    api_code     text    NOT NULL,                 -- 'hard_reject', 'underwriter', ...
    title        jsonb   NOT NULL,
    condition    jsonb   NOT NULL,                 -- {"fact": "results.has_reject_tag", "params": {"tag": "hard"}, ...}
    badge        text    NOT NULL DEFAULT 'zinc',  -- rose / amber / blue / emerald
    is_enabled   boolean NOT NULL DEFAULT true,
    UNIQUE (version_id, code),
    UNIQUE (version_id, priority)
);

-- Инфраструктура интеграций (не версионируется). Секреты — только в env.
CREATE TABLE integrations (
    code         text PRIMARY KEY CHECK (code IN ('mib', 'katm_extractor', 'katm_loader')),
    base_url     text    NOT NULL,
    is_enabled   boolean NOT NULL DEFAULT true,
    timeout_ms   integer NOT NULL,
    settings     jsonb   NOT NULL DEFAULT '{}',
    updated_by   integer REFERENCES auth_user(id),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- =============================================================================
-- 3. Проверки (runtime)
-- =============================================================================

CREATE TABLE checks (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    channel            text   NOT NULL CHECK (channel IN ('portal', 'api')),
    request_id         varchar(64) UNIQUE,         -- идемпотентность API; NULL для портала
    api_client_id      bigint REFERENCES api_clients(id),
    application_id     bigint,                     -- ID заявки во внешней системе
    organization_id    bigint NOT NULL REFERENCES organizations(id),
    ruleset_version_id bigint REFERENCES ruleset_versions(id), -- фиксируется при старте
    branch_id          bigint REFERENCES branches(id),
    created_by         integer REFERENCES auth_user(id),
    client_type        text   NOT NULL DEFAULT 'new' CHECK (client_type IN ('new', 'old')),
    pinfl              varchar(14) NOT NULL DEFAULT '' CHECK (pinfl = '' OR pinfl ~ '^[0-9]{14}$'), -- для КАТМ PDF известен после разбора
    check_mode         text   NOT NULL CHECK (check_mode IN ('katm_upload', 'katm_loader', 'mib_only')),
    applicant          jsonb,                      -- паспорт, MRZ, телефон, адрес, сумма, срок — удаляется вместе с PDF через 30 дней
    applicant_purged_at timestamptz,
    body_hash          varchar(64),
    status             text   NOT NULL DEFAULT 'queued'
                       CHECK (status IN ('queued', 'mib', 'katm', 'evaluating', 'done', 'error')),
    resume_status      text,                       -- с какого шага продолжит повторный POST
    verdict_code       text,                       -- verdict_policies.api_code
    verdict            jsonb,                      -- {"title": {...}, "badge": "...", "reasons": [...], "own_history": {...}}
    error              jsonb,                      -- {"code": "katm_frozen", "message": "...", "retryable": true}
    attempts           smallint NOT NULL DEFAULT 0,
    locked_by          text,                       -- воркер
    locked_at          timestamptz,
    created_at         timestamptz NOT NULL DEFAULT now(),
    started_at         timestamptz,
    finished_at        timestamptz
);
CREATE INDEX checks_queue      ON checks (created_at) WHERE status IN ('queued', 'mib', 'katm', 'evaluating');
CREATE INDEX checks_pinfl      ON checks (pinfl, created_at DESC);
CREATE INDEX checks_app        ON checks (application_id);
CREATE INDEX checks_branch     ON checks (branch_id, created_at DESC);
CREATE INDEX checks_verdict    ON checks (verdict_code, created_at DESC);

-- Каждый вызов внешнего сервиса (вместо raw_mib / raw_katm в msfs)
CREATE TABLE check_source_calls (
    id            bigserial PRIMARY KEY,
    check_id      uuid   NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    source        text   NOT NULL,                 -- mib_debt / mib_fly_limit / mib_loan_history / katm_loader / katm_extractor
    attempt       smallint NOT NULL DEFAULT 1,
    status        text   NOT NULL
                  CHECK (status IN ('ok', 'timeout', 'offline', 'http_error', 'invalid', 'frozen', 'skipped')),
    http_status   smallint,
    duration_ms   integer,
    requested_at  timestamptz NOT NULL DEFAULT now(),
    response      jsonb,                           -- хранится бессрочно (история, симулятор)
    error         text                             -- замаскировано
);
CREATE INDEX check_source_calls_check ON check_source_calls (check_id, source);

CREATE TABLE katm_reports (
    id                bigserial PRIMARY KEY,
    check_id          uuid   NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    source            text   NOT NULL CHECK (source IN ('loader', 'upload')),
    client_type       text   CHECK (client_type IN ('new', 'old')),  -- для upload по API
    file_path         text,
    file_sha256       char(64),
    file_size         integer,
    report_type_code  smallint,                    -- 177 InfoScore / 188 Universal
    report_date       date,
    subject_pinfl     char(14),
    extracted         jsonb,                       -- ответ /extract-universal
    uploaded_by       integer REFERENCES auth_user(id),
    created_at        timestamptz NOT NULL DEFAULT now(),
    purged_at         timestamptz                  -- PDF удалён через FILE_RETENTION_DAYS (30 дней); extracted остаётся
);
CREATE INDEX katm_reports_check ON katm_reports (check_id, created_at DESC);

-- Посчитанные метрики: объяснимость и быстрый симулятор
CREATE TABLE check_metrics (
    check_id      uuid NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    metric_code   text NOT NULL REFERENCES metric_definitions(code),
    params_hash   char(16) NOT NULL,
    params        jsonb NOT NULL DEFAULT '{}',
    value         jsonb,
    status        text NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'missing', 'error')),
    PRIMARY KEY (check_id, metric_code, params_hash)
);

-- Результат по каждому стоп-фактору
CREATE TABLE check_factor_results (
    id               bigserial PRIMARY KEY,
    check_id         uuid   NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    rule_id          bigint REFERENCES rules(id) ON DELETE SET NULL,
    rule_code        text   NOT NULL,              -- копия, переживает удаление правила
    level            smallint,
    eval_order       integer NOT NULL,
    original_result  text   NOT NULL CHECK (original_result IN ('pass', 'reject', 'manual', 'skipped', 'not_applicable')),
    result           text   NOT NULL CHECK (result IN ('pass', 'reject', 'manual', 'skipped', 'exception', 'not_applicable')),
    exception_code   text,
    value            jsonb,                        -- сырое значение метрики
    threshold        jsonb,                        -- применённый порог
    title            jsonb  NOT NULL,              -- снимок на 3 языках
    value_display    jsonb  NOT NULL,
    threshold_display jsonb,
    matched_outcome  smallint,
    reason           jsonb,                        -- {"ru": "МИБ не ответил вовремя"}
    UNIQUE (check_id, rule_code)
);

CREATE TABLE check_events (
    id           bigserial PRIMARY KEY,
    check_id     uuid NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    from_status  text,
    to_status    text NOT NULL,
    message      text,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX check_events_check ON check_events (check_id, created_at);

-- =============================================================================
-- 4. Аудит и симулятор
-- =============================================================================

CREATE TABLE audit_log (
    id           bigserial PRIMARY KEY,
    actor_id     integer REFERENCES auth_user(id),
    actor_type   text NOT NULL CHECK (actor_type IN ('user', 'api', 'system')),
    action       text NOT NULL,                    -- create / update / delete / submit / approve / reject / publish / rollback / login
    entity_type  text NOT NULL,                    -- product / rule / rule_exception / verdict_policy / parameter / ...
    organization_id bigint REFERENCES organizations(id),
    entity_id    text,
    version_id   bigint REFERENCES ruleset_versions(id),
    diff         jsonb,                            -- {"field": [old, new]}
    ip           inet,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_entity ON audit_log (entity_type, entity_id, created_at DESC);
CREATE INDEX audit_log_time   ON audit_log (created_at DESC);

CREATE TABLE simulation_runs (
    id             bigserial PRIMARY KEY,
    version_id     bigint NOT NULL REFERENCES ruleset_versions(id) ON DELETE CASCADE,
    baseline_version_id bigint REFERENCES ruleset_versions(id),
    sample_filter  jsonb  NOT NULL,                -- {"from": "...", "to": "...", "branch_ids": [...], "limit": 1000}
    status         text   NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'error')),
    total          integer,
    changed        integer,
    summary        jsonb,                          -- матрица было → стало по вердиктам
    created_by     integer REFERENCES auth_user(id),
    created_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz
);

CREATE TABLE simulation_results (
    run_id        bigint NOT NULL REFERENCES simulation_runs(id) ON DELETE CASCADE,
    check_id      uuid   NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    old_verdict   text,
    new_verdict   text,
    factor_diff   jsonb,                           -- [{"code": "S-6", "old": "reject", "new": "pass"}]
    PRIMARY KEY (run_id, check_id)
);
CREATE INDEX simulation_results_changed ON simulation_results (run_id) WHERE old_verdict IS DISTINCT FROM new_verdict;
