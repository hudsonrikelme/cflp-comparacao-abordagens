"""Verifica que alns_cflp.py e o notebook do experimento executam o mesmo
algoritmo: mesma instância, mesma semente e mesmo orçamento devem produzir custo,
número de iterações e instalações abertas idênticos.

A parada é feita por número de iterações, e não por tempo, para que a execução
seja determinística e a comparação tenha sentido.

Uso:
    python verificar_equivalencia.py <raiz> [notebook] [iteracoes]
"""

import json
import sys
from pathlib import Path

import alns_cflp as alns

MARCADORES = ("LIMITE_S = 300.0", "def ler_instancia", "def executar")
# as células acima trazem configuração, leitura e o núcleo com as duas avaliações


def carregar_notebook(caminho):
    nb = json.loads(Path(caminho).read_text(encoding="utf-8"))
    codigo = [c for c in nb["cells"] if c["cell_type"] == "code"]
    ns = {"__name__": "__equivalencia__"}
    for marcador in MARCADORES:
        fonte = next((''.join(c["source"]) for c in codigo
                      if marcador in ''.join(c["source"])), None)
        if fonte is None:
            raise SystemExit("célula com %r não encontrada no notebook" % marcador)
        exec(compile(fonte, "notebook", "exec"), ns)
    return ns


def main(raiz, caminho_nb="ALNSExperimentoFluxo.ipynb", iteracoes=2000):
    raiz, iteracoes = Path(raiz), int(iteracoes)
    alns.carregar_referencias(raiz)
    todas = alns.listar_instancias(raiz)
    if not todas:
        raise SystemExit("nenhuma instância encontrada sob %s" % raiz)
    alvo = min(todas, key=lambda x: x["tamanho"])
    print("instância: %s (bed %s)" % (alvo["nome"], alvo["bed"]))
    print("parada por iterações: %d\n" % iteracoes)

    ns = carregar_notebook(caminho_nb)

    campos = ("custo_total", "iteracoes", "instalacoes_abertas", "passos",
              "clientes_fracionados", "custo_fixo", "custo_envio")
    falhas = 0
    for rotulo, params in (
            ("padrão", dict(taxa_destruicao=0.02, decaimento=0.8,
                            scores=(25.0, 15.0, 8.0, 1.0), temp_final_rel=1e-3)),
            ("alternativa", dict(taxa_destruicao=0.15, decaimento=0.95,
                                 scores=(33.0, 9.0, 13.0, 0.0), temp_final_rel=1e-2))):
        alns.PARAMS.update(params)
        ns["TAXA_DESTRUICAO"] = params["taxa_destruicao"]
        ns["DECAIMENTO"] = params["decaimento"]
        ns["SCORES"] = list(params["scores"])
        ns["TEMP_FINAL_REL"] = params["temp_final_rel"]
        ns["VIES_SELECAO"] = alns.PARAMS["vies_selecao"]
        ns["TEMP_INICIAL_REL"] = alns.PARAMS["temp_inicial_rel"]

        dados_m = alns.ler_instancia(alvo["arquivo"])
        dados_n = ns["ler_instancia"](alvo["arquivo"])
        rm = alns.executar(dados_m, 42, 10_000.0, iteracoes, iteracoes)
        rn = ns["executar"](dados_n, 42, 10_000.0, iteracoes, iteracoes)

        print("configuração %s:" % rotulo)
        for campo in campos:
            a, b = rm.get(campo), rn.get(campo)
            igual = (abs(a - b) < 1e-9) if isinstance(a, float) else (a == b)
            falhas += not igual
            print("   %-22s módulo %-18s notebook %-18s %s"
                  % (campo, "%.6f" % a if isinstance(a, float) else a,
                     "%.6f" % b if isinstance(b, float) else b,
                     "ok" if igual else "DIVERGE"))
        print()

    if falhas:
        raise SystemExit("%d divergência(s): o módulo e o notebook NÃO são equivalentes" % falhas)
    print("módulo e notebook equivalentes — OK")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(*sys.argv[1:])
