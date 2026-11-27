"""Descrição das colunas das views. Fonte única para o painel e para o prompt do modelo."""

DICIONARIO = {
    "v_unidade": {
        "sigla": "Código da unidade (ex.: NOR1)", "nome": "Nome da base", "regional": "Uma das 6 regionais",
    },
    "v_tecnico": {
        "tecnico_id": "Identificador do técnico", "matricula": "Matrícula fictícia: T seguido de 5 dígitos",
        "nome": "Nome fictício", "nivel": "Técnico I ou Técnico II", "unidade_sigla": "Unidade do técnico",
        "regional": "Regional da unidade", "tutor_nome": "Tutor responsável",
        "data_inicio": "Início no programa (todos em 07/09/2026)", "ativo": "1 = ativo, 0 = desligado",
        "data_desligamento": "Data do desligamento (só quando ativo = 0)",
    },
    "v_checklist": {
        "checklist_id": "Identificador", "codigo": "Código do checklist: CHK- seguido de 6 dígitos",
        "tecnico_id": "Técnico avaliado", "unidade_sigla": "Unidade", "regional": "Regional",
        "semana": "Semana do programa, 1 a 12", "ciclo": "CICLO_30 (sem. 1–4), CICLO_60 (5–8), CICLO_90 (9–12)",
        "data_avaliacao": "Data do checklist (AAAA-MM-DD)",
        "avaliador_perfil": "TUTOR, SUPERVISOR, TST (técnico de segurança) ou GERENTE",
        "avaliador_nome": "Quem avaliou", "tutor_nome": "Tutor do técnico",
        "seg_apr": "Análise preliminar de risco", "seg_epi_epc": "EPI e EPC",
        "seg_desenergizacao": "Desenergização (item crítico)", "seg_aterramento": "Aterramento (item crítico)",
        "seg_altura_isolamento": "Trabalho em altura e isolamento", "seg_recusa_risco": "Direito de recusa (item crítico)",
        "tem_nao_conformidade": "1 se algum item de segurança foi NAO_CONFORME",
        "indice_seguranca": "% de itens conformes entre os aplicáveis",
        "tec_interpretacao_os": "Nota 1–5: interpretação da ordem de serviço",
        "tec_qualidade_montagem": "Nota 1–5: qualidade da montagem", "tec_uso_ferramentas": "Nota 1–5: uso de ferramentas",
        "tec_diagnostico": "Nota 1–5: diagnóstico", "tec_ritmo_foco": "Nota 1–5: ritmo e foco",
        "media_tecnica": "Média das 5 notas técnicas",
        "comp_receptividade": "Nota 1–5: receptividade", "comp_comunicacao": "Nota 1–5: comunicação",
        "comp_cuidado_veiculo": "Nota 1–5: cuidado com o veículo", "comp_postura_cliente": "Nota 1–5: postura com o cliente",
        "media_comportamental": "Média das 4 notas comportamentais",
        "indice_global": "0,4 × segurança + 0,3 × técnica × 20 + 0,3 × comportamental × 20",
        "parecer": "EVOLUCAO_SATISFATORIA, ATENCAO_REQUERIDA ou ALERTA_CRITICO",
        "canal": "CELULAR ou INTRANET", "status_tratativa": "NAO_APLICAVEL, ABERTO, EM_TRATATIVA ou CONCLUIDO",
    },
}
