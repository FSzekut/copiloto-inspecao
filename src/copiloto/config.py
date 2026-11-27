"""Configuração única: caminhos, semente e data de referência."""
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DIR_DADOS = RAIZ / "data"
CAMINHO_BANCO = DIR_DADOS / "inspecao.db"
DIR_OUTPUTS = RAIZ / "outputs"
DIR_LOGS = RAIZ / "logs"

SEMENTE = 20261127

# Semana 1 começa nesta segunda-feira; o programa tem 12 semanas (ciclos de 30, 60 e 90 dias).
INICIO_PROGRAMA = date(2026, 9, 7)
SEMANAS = 12

# "Hoje" para a avaliação: perguntas com "últimas N semanas" contam a partir daqui.
DATA_REFERENCIA = date(2026, 11, 30)

# Views que o modelo pode consultar (P3). Tabelas cruas nunca.
VIEWS_PERMITIDAS = ("v_checklist", "v_tecnico", "v_unidade")


# Modelo da fase 1 (decisão de 27/11: Claude Haiku pela API)
MODELO_API = "claude-haiku-5-5"
EFFORT_API = "medium"          # padrão do Haiku 5.5, escrito explicitamente; a avaliação decide se muda


def carregar_env() -> None:
    """Lê RAIZ/.env (KEY=valor) para o ambiente, sem sobrescrever o que já existir. O .env não vai para o git."""
    import os
    caminho = RAIZ / ".env"
    if not caminho.exists():
        return
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            chave, valor = linha.split("=", 1)
            os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))
