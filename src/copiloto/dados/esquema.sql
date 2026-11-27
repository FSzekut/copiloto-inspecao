-- Esquema do banco sintético. Os nomes espelham um checklist real de inspeção, com vocabulário de manutenção de campo,
-- para que a migração seja só criar views com estes mesmos nomes sobre o banco real.

PRAGMA foreign_keys = ON;

CREATE TABLE unidade (
    sigla     TEXT PRIMARY KEY,
    nome      TEXT NOT NULL,
    regional  TEXT NOT NULL
);

CREATE TABLE tecnico (
    id                 INTEGER PRIMARY KEY,
    matricula          TEXT NOT NULL UNIQUE,
    nome               TEXT NOT NULL,
    nivel              TEXT NOT NULL,                  -- 'Técnico I', 'Técnico II'
    unidade_sigla      TEXT NOT NULL REFERENCES unidade(sigla),
    tutor_nome         TEXT NOT NULL,
    data_inicio        TEXT NOT NULL,                  -- ISO, AAAA-MM-DD
    ativo              INTEGER NOT NULL CHECK (ativo IN (0, 1)),
    data_desligamento  TEXT                            -- preenchida só quando ativo = 0
);

CREATE TABLE checklist (
    id                      INTEGER PRIMARY KEY,
    codigo                  TEXT NOT NULL UNIQUE,      -- 'CHK-000123'
    tecnico_id              INTEGER NOT NULL REFERENCES tecnico(id),
    unidade_sigla           TEXT NOT NULL REFERENCES unidade(sigla),
    semana                  INTEGER NOT NULL CHECK (semana BETWEEN 1 AND 12),
    ciclo                   TEXT NOT NULL CHECK (ciclo IN ('CICLO_30', 'CICLO_60', 'CICLO_90')),
    data_avaliacao          TEXT NOT NULL,
    avaliador_perfil        TEXT NOT NULL CHECK (avaliador_perfil IN ('TST', 'SUPERVISOR', 'TUTOR', 'GERENTE')),
    avaliador_nome          TEXT NOT NULL,
    tutor_nome              TEXT NOT NULL,

    -- Itens de segurança: CONFORME, NAO_CONFORME ou NAO_SE_APLICA
    seg_apr                 TEXT NOT NULL,
    seg_epi_epc             TEXT NOT NULL,
    seg_desenergizacao      TEXT NOT NULL,
    seg_aterramento         TEXT NOT NULL,
    seg_altura_isolamento   TEXT NOT NULL,
    seg_recusa_risco        TEXT NOT NULL,
    tem_nao_conformidade    INTEGER NOT NULL CHECK (tem_nao_conformidade IN (0, 1)),
    indice_seguranca        REAL NOT NULL,             -- % de itens conformes entre os aplicáveis

    -- Notas de 1 a 5
    tec_interpretacao_os    INTEGER NOT NULL CHECK (tec_interpretacao_os BETWEEN 1 AND 5),
    tec_qualidade_montagem  INTEGER NOT NULL CHECK (tec_qualidade_montagem BETWEEN 1 AND 5),
    tec_uso_ferramentas     INTEGER NOT NULL CHECK (tec_uso_ferramentas BETWEEN 1 AND 5),
    tec_diagnostico         INTEGER NOT NULL CHECK (tec_diagnostico BETWEEN 1 AND 5),
    tec_ritmo_foco          INTEGER NOT NULL CHECK (tec_ritmo_foco BETWEEN 1 AND 5),
    media_tecnica           REAL NOT NULL,
    comp_receptividade      INTEGER NOT NULL CHECK (comp_receptividade BETWEEN 1 AND 5),
    comp_comunicacao        INTEGER NOT NULL CHECK (comp_comunicacao BETWEEN 1 AND 5),
    comp_cuidado_veiculo    INTEGER NOT NULL CHECK (comp_cuidado_veiculo BETWEEN 1 AND 5),
    comp_postura_cliente    INTEGER NOT NULL CHECK (comp_postura_cliente BETWEEN 1 AND 5),
    media_comportamental    REAL NOT NULL,
    indice_global           REAL NOT NULL,

    parecer                 TEXT NOT NULL CHECK (parecer IN ('EVOLUCAO_SATISFATORIA', 'ATENCAO_REQUERIDA', 'ALERTA_CRITICO')),
    canal                   TEXT NOT NULL CHECK (canal IN ('CELULAR', 'INTRANET')),
    status_tratativa        TEXT NOT NULL CHECK (status_tratativa IN ('NAO_APLICAVEL', 'ABERTO', 'EM_TRATATIVA', 'CONCLUIDO')),

    -- Campos que NÃO entram nas views (P2 e superfície mínima)
    pontos_destaque         TEXT NOT NULL,
    acoes_corretivas        TEXT NOT NULL,
    assinatura_base64       TEXT NOT NULL,
    gps_latitude            REAL,
    gps_longitude           REAL,

    UNIQUE (tecnico_id, semana)
);

-- Usuários do copiloto (sintéticos). Fora das views: o modelo nunca lê esta tabela. Quem é o usuário vem do login.
CREATE TABLE usuario (
    login          TEXT PRIMARY KEY,
    nome           TEXT NOT NULL,
    perfil         TEXT NOT NULL CHECK (perfil IN ('ADMIN', 'SESMT', 'GESTOR', 'CONSULTA')),
    unidade_sigla  TEXT REFERENCES unidade(sigla),   -- só para GESTOR de unidade
    regional       TEXT                               -- GESTOR de regional (sem unidade)
);

CREATE INDEX ix_checklist_tecnico ON checklist(tecnico_id);
CREATE INDEX ix_checklist_unidade_semana ON checklist(unidade_sigla, semana);

-- ===== Views da lista branca: as únicas que o modelo conhece e o validador aceita =====

CREATE VIEW v_unidade AS
SELECT sigla, nome, regional
FROM unidade;

CREATE VIEW v_tecnico AS
SELECT t.id AS tecnico_id, t.matricula, t.nome, t.nivel, t.unidade_sigla, u.regional,
       t.tutor_nome, t.data_inicio, t.ativo, t.data_desligamento
FROM tecnico t
JOIN unidade u ON u.sigla = t.unidade_sigla;

CREATE VIEW v_checklist AS
SELECT c.id AS checklist_id, c.codigo, c.tecnico_id, c.unidade_sigla, u.regional,
       c.semana, c.ciclo, c.data_avaliacao, c.avaliador_perfil, c.avaliador_nome, c.tutor_nome,
       c.seg_apr, c.seg_epi_epc, c.seg_desenergizacao, c.seg_aterramento, c.seg_altura_isolamento,
       c.seg_recusa_risco, c.tem_nao_conformidade, c.indice_seguranca,
       c.tec_interpretacao_os, c.tec_qualidade_montagem, c.tec_uso_ferramentas, c.tec_diagnostico,
       c.tec_ritmo_foco, c.media_tecnica,
       c.comp_receptividade, c.comp_comunicacao, c.comp_cuidado_veiculo, c.comp_postura_cliente,
       c.media_comportamental, c.indice_global, c.parecer, c.canal, c.status_tratativa
FROM checklist c
JOIN unidade u ON u.sigla = c.unidade_sigla;
