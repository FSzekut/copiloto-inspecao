"""O que o usuário vê: frases por template (spec, seção 6.5) e a tabela do resultado.

P1: em respondida, recusada e falhou, todo texto vem daqui. O único texto do modelo que chega ao usuário é a pergunta
de esclarecimento. A explicação de recusa que o modelo escreve vai só para o registro.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from copiloto.sql.executor import LIMITE_PADRAO
from copiloto.sql.gerador import Resposta

RECUSAS = {
    "pedido_de_escrita": "O copiloto só consulta os checklists; não altera nem apaga registros.",
    "dado_nao_disponivel": ("Essa informação não existe nos checklists. Dá para perguntar sobre técnicos, unidades, "
                            "semanas, itens de segurança, notas e pareceres."),
    "fora_do_escopo": "Essa pergunta não é sobre os checklists de inspeção.",
    "outro": "Não consegui transformar essa pergunta numa consulta. Tente reformular.",
}
FALHOU = "Não consegui montar uma consulta válida para essa pergunta. Tente reformular ou dividir em partes."
VAZIO = "Não encontrei registros para essa pergunta."


@dataclass
class Saida:
    texto: str
    colunas: list[str] = field(default_factory=list)
    linhas: list[tuple] = field(default_factory=list)
    sql: str | None = None          # mostrado em "ver consulta"
    truncado: bool = False


def fmt_valor(v) -> str:
    """Número no formato brasileiro (vírgula decimal, ponto de milhar); o resto como texto."""
    if v is None:
        return "–"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int):
        return f"{v:,}".replace(",", ".")
    if isinstance(v, float):
        s = f"{v:,.2f}" if abs(v) < 1e6 else f"{v:,.0f}"
        s = s.replace(",", "§").replace(".", ",").replace("§", ".")
        return s.rstrip("0").rstrip(",") if "," in s else s
    return str(v)


def formatar(resposta: Resposta, escopo: str | None = None) -> Saida:
    """`escopo` é a frase do possessivo, como "na sua unidade (LES2)". Sem ela, vem do usuário da resposta, e só
    quando o SQL usou escopo_unidades() ou escopo_regionais() (a pergunta tinha possessivo)."""
    if escopo is None and resposta.escopo and resposta.sql:
        if "escopo_unidades" in resposta.sql:
            escopo = resposta.escopo.frase
        elif "escopo_regionais" in resposta.sql:
            escopo = resposta.escopo.frase_regional
    d = resposta.decisao
    sufixo = f" {escopo}" if escopo else ""
    if resposta.desfecho == "esclarecer":
        return Saida(texto=f"Preciso de um esclarecimento: {d.mensagem.strip()}")
    if resposta.desfecho == "recusada":
        return Saida(texto=RECUSAS.get(d.motivo, RECUSAS["outro"]))
    if resposta.desfecho == "falhou":
        return Saida(texto=FALHOU)

    r = resposta.resultado
    if not r.linhas:
        texto = VAZIO if not sufixo else f"Não encontrei registros para essa pergunta{sufixo}."
    elif len(r.linhas) == 1 and len(r.colunas) == 1:
        texto = f"Resposta{(' ' + escopo) if escopo else ''}: {fmt_valor(r.linhas[0][0])}."
    else:
        n = len(r.linhas)
        texto = f"{fmt_valor(n)} resultado{'s' if n != 1 else ''}{sufixo}."
        if r.truncado:
            texto += f" Mostrando os primeiros {fmt_valor(LIMITE_PADRAO if n >= LIMITE_PADRAO else n)}."
    return Saida(texto=texto, colunas=r.colunas, linhas=r.linhas, sql=r.sql, truncado=r.truncado)


def tabela_texto(saida: Saida, max_linhas: int = 30) -> str:
    """Tabela em texto de largura fixa, para a CLI."""
    if not saida.colunas:
        return ""
    linhas = [[fmt_valor(v) for v in linha] for linha in saida.linhas[:max_linhas]]
    larg = [max(len(c), *(len(l[i]) for l in linhas)) if linhas else len(c) for i, c in enumerate(saida.colunas)]
    sep = "  "
    out = [sep.join(c.ljust(larg[i]) for i, c in enumerate(saida.colunas)),
           sep.join("-" * w for w in larg)]
    for l in linhas:
        out.append(sep.join(v.rjust(larg[i]) if _num(v) else v.ljust(larg[i]) for i, v in enumerate(l)))
    if len(saida.linhas) > max_linhas:
        out.append(f"… mais {len(saida.linhas) - max_linhas} linha(s)")
    return "\n".join(out)


def _num(s: str) -> bool:
    return s.replace(".", "").replace(",", "").replace("-", "").isdigit()
