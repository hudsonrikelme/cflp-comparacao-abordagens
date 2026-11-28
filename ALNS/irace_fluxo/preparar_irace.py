"""Gera a divisão treino/teste para a configuração automática com irace.

A divisão é estratificada por (test bed, razão de capacidade r), porque a folga de
capacidade domina a dificuldade das instâncias, e é extraída do grupo de menor
dimensão, para que cada execução do configurador seja rápida. Treino e teste são
disjuntos: réplicas diferentes da mesma célula (bed, r).

Uso:
    python preparar_irace.py "D:/IFNMG/TCC/CFLP/BasedeDados"
"""

import sys
from pathlib import Path

import alns_cflp as alns

POR_CELULA_TREINO = 1
POR_CELULA_TESTE = 1


def celula_r(dados):
    r = dados["capacidade_total"] / dados["demanda_total"]
    return min(alns.RAZOES_PUBLICADAS, key=lambda x: abs(x - r))


def main(raiz):
    raiz = Path(raiz)
    if not raiz.is_dir():
        raise SystemExit("raiz não encontrada: %s" % raiz)

    alns.carregar_referencias(raiz)
    todas = alns.listar_instancias(raiz)
    if not todas:
        raise SystemExit("nenhuma instância .plc encontrada sob %s" % raiz)

    grupo = min({i["grupo"] for i in todas}, key=lambda g: dict(
        (x["grupo"], x["tamanho"]) for x in todas)[g])
    print("grupo escolhido (menor dimensão): %s" % grupo)

    candidatas = {}
    for inst in sorted((i for i in todas if i["grupo"] == grupo),
                       key=lambda x: (x["bed"], x["ordem"])):
        ref = alns.referencia_de(inst["bed"], inst["nome"])
        if ref is None or not ref["tem_valor"]:
            continue
        chave = (inst["bed"], celula_r(alns.ler_instancia(inst["arquivo"])))
        candidatas.setdefault(chave, []).append(inst)

    treino, teste = [], []
    for chave in sorted(candidatas):
        fila = candidatas[chave]
        treino.extend(fila[:POR_CELULA_TREINO])
        teste.extend(fila[POR_CELULA_TREINO:POR_CELULA_TREINO + POR_CELULA_TESTE])

    for nome, conjunto in (("instancias-treino.txt", treino),
                           ("instancias-teste.txt", teste)):
        Path(nome).write_text("\n".join(i["arquivo"] for i in conjunto) + "\n")
        print("\n%s: %d instâncias" % (nome, len(conjunto)))
        for i in conjunto:
            print("   bed %s  %s" % (i["bed"], i["nome"]))

    usadas = {i["nome"] for i in treino} | {i["nome"] for i in teste}
    print("\ntotal de instâncias da base: %d" % len(todas))
    print("usadas na configuração: %d (%.1f%%)"
          % (len(treino) + len(teste), 100.0 * (len(treino) + len(teste)) / len(todas)))
    print("intocadas pela configuração: %d"
          % sum(1 for i in todas if i["nome"] not in usadas))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
