#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Teste de viabilidade do PyPy nas instancias de larga escala do CFLP.

Este script NAO e o experimento: ele existe para medir se o Python, mesmo
acelerado pelo PyPy, consegue resolver as instancias de larga escala dentro do
limite de 300 s da metodologia.

Rodar:
    pypy3 teste_pypy.py
    python3 teste_pypy.py

Saidas, na pasta deste arquivo:
    resultados_pypy.jsonl
    resultados_pypy.csv
"""

import csv
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

# ----------------------------------------------------------------- configuracao
RAIZ = r'caminho/para/as/instancias'
HEURISTICA = r'heuristica.py'

LIMITE = 300            # segundos por instancia, limite da metodologia
BEDS = ['A', 'B', 'C']  # conjuntos a processar
GRUPOS = []             # vazio = todos. Ex.: ['p1000-1000']
MAX_INSTANCIAS = 0      # 0 = todas, aplicado depois de UMA_POR_GRUPO


UMA_POR_GRUPO = True

PROCESSOS = 1

# ------------------------------------------------------------------------------

EPS = 1e-9
AQUI = os.path.dirname(os.path.abspath(__file__))

PASTAS = {
    'A': os.path.join(RAIZ, 'Avella', 'Test bedA'),
    'B': os.path.join(RAIZ, 'Avella', 'Test bedB'),
    'C': os.path.join(RAIZ, 'Guastaroba'),
}

ORDEM = ['p1000-1000', 'p1200-3000', 'p2000-2000', 'p800-4400', 'p1000-4000']


def ler_instancia(caminho):
    """Le um arquivo .plc.

    Formato documentado por Avella et al. (2009) e por Guastaroba e Speranza
    (2012):

        m n              instalacoes, clientes
        d_1 ... d_n      demanda de cada cliente
        u_1 ... u_m      capacidade de cada instalacao
        f_1 ... f_m      custo fixo de abertura
        c_11 ... c_1n    custo de UMA unidade, uma linha por instalacao
        ...
        c_m1 ... c_mn

    """
    with open(caminho) as arquivo:
        tokens = arquivo.read().split()

    total = len(tokens)
    a = int(float(tokens[0]))
    b = int(float(tokens[1]))

    if total == 2 + b + 2 * a + a * b:
        m, n = a, b          # cabecalho na ordem "m n"
    elif total == 2 + a + 2 * b + a * b:
        m, n = b, a          # cabecalho na ordem "n m"
    else:
        raise ValueError(
            'arquivo com %d valores; nao corresponde a %d x %d em nenhuma '
            'das duas ordens possiveis' % (total, a, b))

    k = 2
    demandas = [float(t) for t in tokens[k:k + n]]; k += n
    capacidades = [float(t) for t in tokens[k:k + m]]; k += m
    fixos = [float(t) for t in tokens[k:k + m]]; k += m
    custos = [[float(t) for t in tokens[k + j * n:k + (j + 1) * n]]
              for j in range(m)]
    del tokens

    return m, n, demandas, capacidades, fixos, custos


_heuristica = None


def obter_heuristica():
    """Carrega a heuristica uma vez por processo, do arquivo original."""
    global _heuristica
    if _heuristica is None:
        from typing import List, Tuple
        ambiente = {'List': List, 'Tuple': Tuple}
        caminho = HEURISTICA
        if not os.path.isabs(caminho):
            caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), caminho)
        with open(caminho, encoding='utf-8') as arquivo:
            exec(arquivo.read(), ambiente)
        _heuristica = ambiente['select_next_assignment']
    return _heuristica


def construir(heuristica, m, n, demandas, capacidades, fixos, custos, limite):
    """Aplica a heuristica passo a passo, do mesmo modo que o avaliador do
    LLM4AD fez durante a evolucao.

    Em cada passo a heuristica escolhe um par (cliente, instalacao) e enviamos
    min(demanda que falta, capacidade que sobra). O custo fixo de uma
    instalacao entra na conta na primeira vez que ela e usada.

    Para quando toda a demanda estiver atendida ou quando o limite de tempo for
    atingido, e devolve o que conseguiu construir nos dois casos.
    """
    demanda = list(demandas)         # quanto falta para cada cliente
    capacidade = list(capacidades)   # quanto sobra em cada instalacao
    aberta = [False] * m
    atribuicoes = [[] for _ in range(m)]
    envios_por_cliente = [0] * n

    custo_envio = 0.0
    custo_fixo = 0.0
    demanda_total = sum(demandas)
    falta = demanda_total
    passos = 0

    inicio = time.perf_counter()
    status = 'concluida'

    while falta > EPS:
        if time.perf_counter() - inicio > limite:
            status = 'tempo_excedido'
            break

        restantes = [i for i in range(n) if demanda[i] > EPS]
        cliente, instalacao = heuristica(atribuicoes, restantes, capacidade,
                                         demanda, custos, fixos, aberta)
        if cliente is None or instalacao is None:
            status = 'sem_par_viavel'
            break

        quantidade = min(demanda[cliente], capacidade[instalacao])
        if quantidade <= EPS:
            status = 'envio_nulo'
            break

        if not aberta[instalacao]:
            aberta[instalacao] = True
            custo_fixo += fixos[instalacao]
        custo_envio += custos[instalacao][cliente] * quantidade

        demanda[cliente] -= quantidade
        capacidade[instalacao] -= quantidade
        atribuicoes[instalacao].append(cliente)
        envios_por_cliente[cliente] += 1
        falta -= quantidade
        passos += 1

    tempo = time.perf_counter() - inicio

    return {
        'status': status,
        # taxa medida; divida o total de passos que o C++ precisou por ela para
        # projetar quanto a instancia inteira levaria neste interpretador
        'passos_por_segundo': round(passos / tempo, 2) if tempo > 0 else 0.0,
        'concluiu_em_300s': status == 'concluida' and tempo <= 300,
        'tempo_construcao_s': round(tempo, 2),
        'passos': passos,
        'demanda_atendida_fracao': round(1 - falta / demanda_total, 6),
        'custo_envio': custo_envio,
        'custo_fixo': custo_fixo,
        'custo_total': custo_envio + custo_fixo,
        'instalacoes_abertas': sum(aberta),
        'clientes_fracionados': sum(1 for v in envios_por_cliente if v > 1),
        'capacidade_respeitada': all(sobra >= -1e-6 for sobra in capacidade),
    }


def resolver(meta):
    """Resolve uma instancia. Roda dentro de um processo separado."""
    registro = dict(meta)
    registro['limite_s'] = LIMITE
    try:
        print('  iniciando %s' % meta['instancia'], flush=True)

        t0 = time.perf_counter()
        m, n, demandas, capacidades, fixos, custos = ler_instancia(meta['arquivo'])
        registro['tempo_leitura_s'] = round(time.perf_counter() - t0, 2)
        registro['m'] = m
        registro['n'] = n
        registro['demanda_total'] = sum(demandas)
        registro['capacidade_total'] = sum(capacidades)
        registro['razao_capacidade_demanda'] = sum(capacidades) / sum(demandas)

        registro.update(construir(obter_heuristica(), m, n, demandas,
                                  capacidades, fixos, custos, LIMITE))
    except Exception as erro:
        registro['status'] = 'erro'
        registro['concluiu_em_300s'] = False
        registro['erro'] = '%s: %s' % (type(erro).__name__, erro)
    return registro


def listar_instancias():
    """Devolve a lista de instancias a processar, das menores para as maiores."""
    lista = []
    for bed in BEDS:
        pasta_bed = PASTAS[bed]
        if not os.path.isdir(pasta_bed):
            print('aviso: pasta do bed %s nao encontrada' % bed)
            continue
        for pasta in sorted(os.listdir(pasta_bed)):
            caminho = os.path.join(pasta_bed, pasta)
            if not os.path.isdir(caminho):
                continue
            grupo = 'p' + pasta.split('-', 1)[1]
            if GRUPOS and grupo not in GRUPOS:
                continue
            for arquivo in sorted(os.listdir(caminho)):
                if arquivo.lower().endswith('.plc'):
                    lista.append({
                        'instancia': arquivo[:-4],
                        'test_bed': bed,
                        'grupo': grupo,
                        'arquivo': os.path.join(caminho, arquivo),
                    })
    lista.sort(key=lambda r: (ORDEM.index(r['grupo']) if r['grupo'] in ORDEM else 99,
                              r['test_bed'],
                              int(r['instancia'].rsplit('-', 1)[-1])))

    if UMA_POR_GRUPO:
        # a primeira instancia de cada grupo, que pela ordenacao acima e a de
        # numero 1 do bed A
        vistos = set()
        reduzida = []
        for r in lista:
            if r['grupo'] in vistos:
                continue
            vistos.add(r['grupo'])
            reduzida.append(r)
        lista = reduzida

    return lista


def gravar_csv(jsonl, destino):
    registros = []
    with open(jsonl, encoding='utf-8') as arquivo:
        for linha in arquivo:
            if linha.strip():
                registros.append(json.loads(linha))
    if not registros:
        return []
    colunas = []
    for r in registros:
        for c in r:
            if c not in colunas:
                colunas.append(c)
    with open(destino, 'w', newline='', encoding='utf-8') as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=colunas)
        escritor.writeheader()
        escritor.writerows(registros)
    return registros


def main():
    instancias = listar_instancias()
    jsonl = os.path.join(AQUI, 'resultados_pypy.jsonl')

    # retoma de onde parou
    ja_feitas = set()
    if os.path.isfile(jsonl):
        with open(jsonl, encoding='utf-8') as arquivo:
            for linha in arquivo:
                if linha.strip():
                    r = json.loads(linha)
                    ja_feitas.add((r['test_bed'], r['instancia']))

    pendentes = [r for r in instancias
                 if (r['test_bed'], r['instancia']) not in ja_feitas]
    if MAX_INSTANCIAS:
        pendentes = pendentes[:MAX_INSTANCIAS]

    print('heuristica : %s' % os.path.basename(HEURISTICA))
    print('limite     : %d s por instancia' % LIMITE)
    print('processos  : %d' % PROCESSOS)
    print('instancias : %d encontradas, %d ja feitas, %d a processar\n'
          % (len(instancias), len(ja_feitas), len(pendentes)))

    t_inicio = time.perf_counter()
    concluidos = 0

    # o processo principal e o unico que escreve no arquivo, entao nao ha
    # risco de duas instancias gravarem ao mesmo tempo
    with ProcessPoolExecutor(max_workers=PROCESSOS) as executor, \
            open(jsonl, 'a', encoding='utf-8') as saida:
        tarefas = {executor.submit(resolver, meta): meta for meta in pendentes}
        for tarefa in as_completed(tarefas):
            registro = tarefa.result()
            saida.write(json.dumps(registro) + '\n')
            saida.flush()
            concluidos += 1
            print('[%d/%d] %s (bed %s) | %s | custo %.2f | %d abertas '
                  '| %.1f%% da demanda | %d passos | %.1f passos/s | %.1fs'
                  % (concluidos, len(pendentes), registro['instancia'],
                     registro['test_bed'], registro['status'],
                     registro.get('custo_total', 0.0),
                     registro.get('instalacoes_abertas', 0),
                     100 * registro.get('demanda_atendida_fracao', 0.0),
                     registro.get('passos', 0),
                     registro.get('passos_por_segundo', 0.0),
                     registro.get('tempo_construcao_s', 0.0)), flush=True)

    print('\ntempo total: %.1f min' % ((time.perf_counter() - t_inicio) / 60))

    registros = gravar_csv(jsonl, os.path.join(AQUI, 'resultados_pypy.csv'))
    if registros:
        print('=' * 60)
        print('instancias registradas     : %d' % len(registros))
        print('concluidas dentro de 300 s : %d'
              % sum(1 for r in registros if r.get('concluiu_em_300s')))
        print('interrompidas pelo limite  : %d'
              % sum(1 for r in registros if r.get('status') == 'tempo_excedido'))
        print('=' * 60)


if __name__ == '__main__':
    main()