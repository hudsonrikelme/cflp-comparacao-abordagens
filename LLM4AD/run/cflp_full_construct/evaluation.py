from __future__ import annotations

from typing import Any

import numpy as np

from llm4ad.base import Evaluation

from .get_instance import GetData
from .template import template_program, task_description

__all__ = ['CFLPFullEvaluation']

EPS = 1e-9


class CFLPFullEvaluation(Evaluation):
    # Avalia heuristicas construtivas para o CFLP completo.

    def __init__(self, n_instance: int = 16, n_facilities: int = 50, n_customers: int = 50,
                 max_demand: int = 20, max_cost: int = 50,
                 capacity_ratios=(1.1, 1.5, 2.0, 4.0),
                 opening_cost_factors=(0.25, 0.5, 1.0, 2.0),
                 seed: int = 2024, timeout_seconds=120, **kwargs):
        super().__init__(
            template_program=template_program,
            task_description=task_description,
            use_numba_accelerate=False,
            timeout_seconds=timeout_seconds,
            **kwargs
        )
        self._datasets = GetData(
            n_instance=n_instance,
            n_facilities=n_facilities,
            n_customers=n_customers,
            max_demand=max_demand,
            max_cost=max_cost,
            capacity_ratios=capacity_ratios,
            opening_cost_factors=opening_cost_factors,
            seed=seed,
        ).generate_instances()

    @staticmethod
    def construir(heuristica, instancia) -> float | None:
        # Aplica a heuristica passo a passo e devolve o custo total z.

        # A cada passo a heuristica escolhe um par (cliente, instalacao) e o
        # simulador envia q = min(demanda restante, capacidade restante). O
        # custo fixo f_j e cobrado na primeira vez que a instalacao e usada.

        # Devolve None se a heuristica der par invalido ou nao progredir, o
        # que faz o LLM4AD descartar aquele algoritmo.

        demandas = instancia['customer_demands'].copy()
        capacidades = instancia['facility_capacities'].copy()
        custos_fixos = instancia['facility_opening_costs']
        custos = instancia['assignment_costs']

        n_instalacoes = len(capacidades)
        abertas = np.zeros(n_instalacoes, dtype=bool)
        atribuicoes = [[] for _ in range(n_instalacoes)]

        z = 0.0
        for _ in range(len(demandas) + n_instalacoes):
            if demandas.sum() <= EPS:
                return z

            restantes = np.flatnonzero(demandas > EPS).tolist()
            escolha = heuristica(atribuicoes, restantes, capacidades,
                                 demandas, custos, custos_fixos, abertas)

            if escolha is None or len(escolha) != 2:
                return None
            cliente, instalacao = escolha
            if cliente is None or instalacao is None:
                return None
            cliente, instalacao = int(cliente), int(instalacao)
            if not (0 <= cliente < len(demandas)):
                return None
            if not (0 <= instalacao < n_instalacoes):
                return None

            quantidade = min(demandas[cliente], capacidades[instalacao])
            if quantidade <= EPS:
                return None

            if not abertas[instalacao]:
                abertas[instalacao] = True
                z += custos_fixos[instalacao]
            z += custos[instalacao, cliente] * quantidade

            demandas[cliente] -= quantidade
            capacidades[instalacao] -= quantidade
            atribuicoes[instalacao].append(cliente)

        return None

    def evaluate_program(self, program_str: str, callable_func: callable, **kwargs) -> Any | None:
        # Media do custo total sobre as instancias, negada. Uma heuristica que
        # falhe em qualquer instancia e descartada, devolvendo None.
        total = 0.0
        for instancia in self._datasets:
            z = self.construir(callable_func, instancia)
            if z is None:
                return None
            total += z
        return -total / len(self._datasets)
