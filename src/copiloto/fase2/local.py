"""Provedor da fase 2: modelo pequeno rodando local (Hugging Face), com ou sem o adaptador LoRA treinado no Colab.

Tem a mesma interface do provedor Claude: a CLI, a página e a avaliação funcionam com qualquer um dos dois.
Aqui nem o esquema nem a pergunta saem da máquina.

Dependências pesadas (torch, transformers, peft, bitsandbytes) só são importadas ao criar o provedor: o resto do
projeto e os testes não precisam delas. Instalação em `requirements-treino.txt`.
"""
from __future__ import annotations

import json
import time

from pydantic import ValidationError

from copiloto.provedores.base import Decisao, Saida, mensagens_do_historico
from copiloto.sql import prompt

MODELO_BASE = "Qwen/Qwen2.5-Coder-1.5B-Instruct"
FALHA = Decisao(tipo="recusar", sql="", motivo="outro", mensagem="O modelo local não produziu um JSON válido.")


def extrair_decisao(texto: str) -> Decisao | None:
    """Acha o primeiro objeto JSON na saída e valida como Decisao. None se não houver JSON válido.

    O modelo pequeno não tem saída estruturada garantida como a API: pode vir texto em volta, ou campos faltando.
    Campos ausentes recebem o valor neutro; tipo inválido descarta.
    """
    inicio = texto.find("{")
    while inicio != -1:
        profundidade = 0
        for i in range(inicio, len(texto)):
            if texto[i] == "{":
                profundidade += 1
            elif texto[i] == "}":
                profundidade -= 1
                if profundidade == 0:
                    try:
                        dados = json.loads(texto[inicio:i + 1])
                    except json.JSONDecodeError:
                        break
                    if isinstance(dados, dict):
                        dados.setdefault("sql", "")
                        dados.setdefault("motivo", "nenhum")
                        dados.setdefault("mensagem", "")
                        try:
                            return Decisao(**{k: dados[k] for k in ("tipo", "sql", "motivo", "mensagem")})
                        except (ValidationError, KeyError):
                            return None
                    break
        inicio = texto.find("{", inicio + 1)
    return None


class ProvedorLocal:
    def __init__(self, modelo_base: str = MODELO_BASE, adaptador: str | None = None, compacto: bool | None = None,
                 quantizar: bool = True, max_new_tokens: int = 320):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        self._torch = torch
        self.tok = AutoTokenizer.from_pretrained(modelo_base, padding_side="left")
        if self.tok.pad_token is None:
            self.tok.pad_token = self.tok.eos_token
        kwargs = {"device_map": "auto"}
        if quantizar:
            # bf16 nativo só da Ampere em diante; T4 e GTX 1650 (Turing) dizem "suportado", mas emulam
            dtype = torch.bfloat16 if torch.cuda.is_available() and torch.cuda.get_device_capability()[0] >= 8 else torch.float16
            kwargs["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=dtype, bnb_4bit_use_double_quant=True)
        self.modelo = AutoModelForCausalLM.from_pretrained(modelo_base, **kwargs)
        if adaptador:
            from peft import PeftModel
            self.modelo = PeftModel.from_pretrained(self.modelo, adaptador)
        self.modelo.eval()
        # Sem adaptador, o modelo precisa dos exemplos (prompt completo); ajustado, usa o prompt compacto
        self.compacto = bool(adaptador) if compacto is None else compacto
        self.sistema = prompt.sistema_compacto() if self.compacto else prompt.sistema()
        self.max_new_tokens = max_new_tokens
        self.nome = f"{modelo_base.split('/')[-1]}{' + LoRA' if adaptador else ''} (local)"

    def _mensagens(self, pergunta, anterior=None, historico=None) -> list[dict]:
        msgs = [{"role": "system", "content": self.sistema}]
        msgs += mensagens_do_historico(historico)
        msgs.append({"role": "user", "content": pergunta})
        if anterior is not None:
            saida_anterior, erro = anterior
            msgs += [{"role": "assistant", "content": saida_anterior.bruto or ""},
                     {"role": "user", "content": prompt.mensagem_de_correcao(erro)}]
        return msgs

    def gerar_lote(self, conversas: list[list[dict]]) -> list[tuple[str, int, int]]:
        """Gera para várias conversas de uma vez (decodificação gulosa). Devolve (texto, tokens de entrada, de saída)."""
        textos = [self.tok.apply_chat_template(c, tokenize=False, add_generation_prompt=True) for c in conversas]
        enc = self.tok(textos, return_tensors="pt", padding=True).to(self.modelo.device)
        with self._torch.no_grad():
            out = self.modelo.generate(**enc, max_new_tokens=self.max_new_tokens, do_sample=False,
                                       pad_token_id=self.tok.pad_token_id)
        novos = out[:, enc["input_ids"].shape[1]:]
        return [(self.tok.decode(n, skip_special_tokens=True), int(m.sum()), int((n != self.tok.pad_token_id).sum()))
                for n, m in zip(novos, enc["attention_mask"])]

    def gerar(self, pergunta: str, anterior=None, historico=None) -> Saida:
        inicio = time.perf_counter()
        texto, n_in, n_out = self.gerar_lote([self._mensagens(pergunta, anterior, historico)])[0]
        ms = round((time.perf_counter() - inicio) * 1000, 1)
        decisao = extrair_decisao(texto) or FALHA
        return Saida(decisao=decisao, modelo=self.nome, ms=ms, uso={"input": n_in, "output": n_out},
                     stop_reason="end_turn" if decisao is not FALHA else "json_invalido", bruto=texto)

