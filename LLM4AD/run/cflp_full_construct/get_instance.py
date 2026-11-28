import numpy as np


class GetData:
    def __init__(self, n_instance: int = 16, n_facilities: int = 50, n_customers: int = 50,
                 max_demand: int = 20, max_cost: int = 50,
                 capacity_ratios=(1.1, 1.5, 2.0, 4.0),
                 opening_cost_factors=(0.25, 0.5, 1.0, 2.0),
                 seed: int = 2024):
        
        # Gera instancias sinteticas para o CFLP classico.

        # Args:
        #     n_instance: Numero de instancias a gerar.
        #     n_facilities: Numero de instalacoes (|J|).
        #     n_customers: Numero de clientes (|I|).
        #     max_demand: Demanda maxima de um cliente.
        #     max_cost: Custo unitario maximo de atendimento.
        #     capacity_ratios: Razoes capacidade total / demanda total a varrer.
        #     opening_cost_factors: Pesos do custo fixo a varrer. O valor alfa
        #         faz o custo fixo total ficar perto de alfa vezes o custo de
        #         transporte de uma solucao de referencia, logo alfa abaixo de 1
        #         da instancias dominadas pelo transporte e acima de 1,
        #         dominadas pela abertura.
        #     seed: Semente do sorteio. Mantenha fixa entre repeticoes do
        #         experimento: as repeticoes medem a variabilidade do modelo de
        #         linguagem, nao a das instancias. Troque a semente apenas para
        #         um teste separado de robustez a outro conjunto de instancias.
        
        self.n_instance = n_instance
        self.n_facilities = n_facilities
        self.n_customers = n_customers
        self.max_demand = max_demand
        self.max_cost = max_cost
        self.capacity_ratios = tuple(capacity_ratios)
        self.opening_cost_factors = tuple(opening_cost_factors)
        self.seed = seed

    def generate_instances(self):
        rng = np.random.default_rng(self.seed)
        instance_data = []

        # cada instancia recebe uma combinacao (razao de capacidade, peso do
        # custo fixo); com 4 razoes, 4 pesos e 16 instancias, cada combinacao
        # aparece exatamente uma vez
        combinacoes = [(razao, fator)
                       for fator in self.opening_cost_factors
                       for razao in self.capacity_ratios]

        for k in range(self.n_instance):
            razao, fator = combinacoes[k % len(combinacoes)]

            # demandas e custos unitarios, como no gerador nativo
            customer_demands = rng.integers(5, self.max_demand + 1,
                                            size=self.n_customers).astype(float)
            assignment_costs = rng.integers(5, self.max_cost + 1,
                                            size=(self.n_facilities,
                                                  self.n_customers)).astype(float)

            demanda_total = customer_demands.sum()

            pesos = rng.integers(5, 101, size=self.n_facilities).astype(float)
            alvo = np.floor(razao * demanda_total)
            exatas = pesos / pesos.sum() * alvo
            capacidades = np.floor(exatas)

            falta = int(alvo - capacidades.sum())
            if falta > 0:
                ordem = np.argsort(-(exatas - capacidades))
                capacidades[ordem[:falta]] += 1.0
            capacidades = np.maximum(capacidades, 1.0)

            custo_minimo_por_cliente = assignment_costs.min(axis=0)
            transporte_referencia = float((custo_minimo_por_cliente * customer_demands).sum())
            instalacoes_referencia = max(1.0, np.ceil(demanda_total / capacidades.mean()))
            base = fator * transporte_referencia / instalacoes_referencia
            facility_opening_costs = np.round(base * rng.uniform(0.75, 1.25,
                                                                 size=self.n_facilities))
            facility_opening_costs = np.maximum(facility_opening_costs, 1.0)

            capacidade_ordenada = np.sort(capacidades)[::-1]
            necessarias = int(np.searchsorted(np.cumsum(capacidade_ordenada),
                                              demanda_total) + 1)
            necessarias = min(necessarias, self.n_facilities)
            abertura_minima = float(np.sort(facility_opening_costs)[:necessarias].sum())
            lower_bound = transporte_referencia + abertura_minima

            instance_data.append({
                'name': 'rand-%dx%d-r%g-f%g-%02d' % (self.n_facilities,
                                                     self.n_customers,
                                                     razao, fator, k),
                'facility_capacities': capacidades,
                'facility_opening_costs': facility_opening_costs,
                'customer_demands': customer_demands,
                'assignment_costs': assignment_costs,
                'capacity_ratio': razao,
                'opening_cost_factor': fator,
                'lower_bound': lower_bound,
            })

        return instance_data
