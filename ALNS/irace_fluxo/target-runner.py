#!/usr/bin/env python3
"""Target runner do irace: executa UMA configuração do ALNS sobre UMA instância e
imprime o custo na saída padrão.

Contrato do irace, conforme o targetCmdline fixado em scenario.txt:
    argv[1] id da configuração
    argv[2] id da instância
    argv[3] semente
    argv[4] instância (caminho do .plc)
    argv[5] bound (vazio sem capping; ignorado aqui)
    argv[6:] os parâmetros da configuração, na forma --nome=valor
"""

import io
import os
import sys
import traceback
import warnings
from datetime import datetime
from pathlib import Path

warnings.filterwarnings("ignore")

AQUI = Path(__file__).resolve().parent
LOG_ERROS = AQUI / "target-runner-erros.log"
CUSTO_FALHA = 1e9   # execução que não concluiu: custo alto, não erro

# Orçamento das execuções de configuração: 60 s por padrão (ALNS_LIMITE_S).
LIMITE_S = float(os.environ.get("ALNS_LIMITE_S", "60"))
# O teto de iterações vem da calibração por célula (seção 6 do experimento),
# reescalado para LIMITE_S. ALNS_ITERACOES força um valor fixo, se definido.
ITERACOES_FIXAS = os.environ.get("ALNS_ITERACOES")


def registrar(mensagem, capturado=""):
    with open(LOG_ERROS, "a", encoding="utf-8") as fh:
        fh.write("%s  %s\n" % (datetime.now().isoformat(timespec="seconds"), mensagem))
        fh.write("  argv: %s\n" % (sys.argv[1:],))
        if capturado.strip():
            fh.write("  stderr capturado:\n%s\n" % capturado)
        rastro = traceback.format_exc()
        if "NoneType: None" not in rastro:
            fh.write(rastro)


def separar_argumentos(argv):
    """Devolve (caminho da instância, dict de opções) a partir de argv."""
    resto = argv[4:]
    corte = next((k for k, a in enumerate(resto) if a.startswith("--")), len(resto))
    pedacos, brutas = resto[:corte], resto[corte:]

    caminho = None
    for fim in range(len(pedacos), 0, -1):
        tentativa = " ".join(pedacos[:fim]).strip().strip('"')
        if tentativa.lower().endswith(".plc"):
            caminho = tentativa
            break
    if caminho is None:
        caminho = " ".join(pedacos).strip().strip('"')

    opcoes = {}
    for arg in brutas:
        if arg.startswith("--") and "=" in arg:
            chave, valor = arg[2:].split("=", 1)
            opcoes[chave] = valor.strip().strip('"')
    return caminho, opcoes


def main():
    if len(sys.argv) < 5:
        raise RuntimeError("argumentos insuficientes")

    caminho, opcoes = separar_argumentos(sys.argv)
    instancia = Path(caminho)
    if not instancia.is_file():
        raise RuntimeError("instância não encontrada: %r" % caminho)

    faltando = {"taxa", "decaimento", "log10tempfinal", "scores"} - set(opcoes)
    if faltando:
        raise RuntimeError("parâmetros ausentes: %s" % ", ".join(sorted(faltando)))

    arquivo_raiz = AQUI / "raiz.txt"
    if not arquivo_raiz.is_file():
        raise RuntimeError("crie raiz.txt com o caminho da base de dados")
    raiz = Path(arquivo_raiz.read_text().strip())
    if not raiz.is_dir():
        raise RuntimeError("raiz inválida: %s" % raiz)

    sys.path.insert(0, str(AQUI))
    import alns_cflp as alns

    alns.carregar_referencias(raiz)
    bed = alns.bed_do_caminho(instancia)
    if bed is None:
        raise RuntimeError("não deduzi o test bed de %s" % instancia)
    ref = alns.referencia_de(bed, instancia.stem)
    if ref is None or not ref["tem_valor"]:
        raise RuntimeError("sem B-KS para %s (bed %s)" % (instancia.stem, bed))

    alns.PARAMS["taxa_destruicao"] = float(opcoes["taxa"])
    alns.PARAMS["decaimento"] = float(opcoes["decaimento"])
    alns.PARAMS["temp_final_rel"] = 10.0 ** float(opcoes["log10tempfinal"])
    alns.PARAMS["scores"] = tuple(float(x) for x in opcoes["scores"].split("/"))

    dados = alns.ler_instancia(instancia)
    teto = (int(ITERACOES_FIXAS) if ITERACOES_FIXAS
            else alns.teto_da_instancia(instancia, bed, LIMITE_S))
    r = alns.executar(dados, int(sys.argv[3]), LIMITE_S, teto, teto)
    if r.get("status") != "concluida":
        return CUSTO_FALHA
    return 100.0 * (r["custo_total"] - ref["valor"]) / ref["valor"]


if __name__ == "__main__":
    # O irace lê stdout e stderr juntos e recusa qualquer coisa que não seja um
    # número. Por isso stderr é desviado para um buffer durante a execução: um
    # aviso do Numba ou de qualquer dependência vai para o log, não para o irace.
    stderr_real, buffer = sys.stderr, io.StringIO()
    sys.stderr = buffer
    try:
        valor = main()
    except Exception as e:
        sys.stderr = stderr_real
        registrar(str(e), buffer.getvalue())
        stderr_real.write("falha registrada em %s: %s\n" % (LOG_ERROS.name, e))
        sys.exit(1)
    sys.stderr = stderr_real
    if buffer.getvalue().strip():
        registrar("avisos durante execução bem-sucedida", buffer.getvalue())
    print("%.6f" % valor)
