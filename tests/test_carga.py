"""Teste de carga rápido (T16): 40 sessões simultâneas com provedor falso."""
import pytest

from copiloto.carga import ProvedorLento, rodar
from copiloto.dados import gerar as g


@pytest.fixture(scope="module")
def banco(tmp_path_factory):
    caminho = tmp_path_factory.mktemp("carga") / "inspecao.db"
    g.gerar(caminho)
    return caminho


def test_40_sessoes_simultaneas(banco, tmp_path):
    latencia, sessoes, turnos = 0.05, 40, 3
    rel, esperado = rodar(ProvedorLento(latencia, variacao=0.2), sessoes, turnos, banco, tmp_path / "c.jsonl")
    r = rel.resumo(esperado)
    assert r["erros"] == 0 and r["respondidas"] == sessoes * turnos
    assert r["isolamento_historico"], "uma sessão recebeu histórico de outra"
    assert r["escopo_correto"], "um gestor recebeu a contagem de outra unidade"
    assert r["linhas_no_registro"] == sessoes * turnos and r["registro_integro"]
    # Em paralelo, o tempo de parede fica perto de turnos × latência, longe de sessões × turnos × latência
    sequencial = sessoes * turnos * latencia
    assert r["tempo_parede_s"] < sequencial / 5
