# Comparação de abordagens para o CFLP

Código e resultados do Trabalho de Conclusão de Curso _Comparação de abordagens estado da
arte para a solução do Problema de Localização de Instalações Capacitado_, do curso de
Bacharelado em Ciência da Computação do Instituto Federal do Norte de Minas Gerais (IFNMG),
_campus_ Montes Claros.

- Autor: Hudson Rikelme Soares Aquino
- Orientador: Prof. Dr. Alberto Alexandre Assis Miranda

O trabalho compara quatro abordagens no _Capacitated Facility Location Problem_ (CFLP), em
445 instâncias de larga escala, com tempo limite de 300 s e uma execução por instância.

## Abordagens

| Pasta     | Abordagem                                                                                                             | Tipo                      |
| --------- | --------------------------------------------------------------------------------------------------------------------- | ------------------------- |
| `LLM4AD/` | Heurística construtiva gerada pelo método EoH da plataforma LLM4AD                                                    | Heurística gerada por LLM |
| `ALNS/`   | _Adaptive Large Neighborhood Search_, com alocação exata por fluxo de custo mínimo e parâmetros calibrados pelo irace | Metaheurística            |
| `Gurobi/` | Gurobi 13.0.3, formulação fraca                                                                                       | _Solver_ exato            |
| `CPLEX/`  | IBM ILOG CPLEX 22.2.0, formulação fraca                                                                               | _Solver_ exato            |

Cada pasta contém o código do experimento, os resultados por instância (`.jsonl` e `.csv`)
e um resumo por grupo de instâncias.

## Instâncias

| _Test Bed_ | Instâncias | Origem                       |
| ---------- | ---------- | ---------------------------- |
| A          | 150        | Avella et al. (2009)         |
| B          | 145        | Avella et al. (2009)         |
| C          | 150        | Guastaroba & Speranza (2012) |

As instâncias não estão incluídas neste repositório. Os _Test Beds_ A e B estão disponíveis
em <http://wpage.unina.it/sforza/test/>, e o _Test Bed_ C em
<https://or-brescia.unibs.it/instances/instances_clfp>.

## Valores de referência

O arquivo `bks_cflp.csv` contém a melhor solução conhecida (BKS) de cada instância, com a
sua origem. A BKS adotada é o menor valor entre as colunas `bks` e `bks_atualizada`, e o
gap é calculado como

$$\text{gap} = 100 \cdot \frac{z - \text{BKS}}{\text{BKS}}$$

| Origem                             | A   | B   | C   | Total |
| ---------------------------------- | --- | --- | --- | ----- |
| Guastaroba & Speranza (2012), B-KS | 138 | 114 | 150 | 402   |
| Guastaroba & Speranza (2012), I-KS | 5   | 4   | 0   | 9     |
| Avella et al. (2009), $z_{UB}$     | 7   | 3   | 0   | 10    |
| Feng et al. (2026), FrontierCO     | 0   | 24  | 0   | 24    |

O arquivo `gaps_por_instancia.csv` reúne o gap de cada abordagem em cada instância.

## Resultados

Gap médio (%) em relação à BKS:

| Abordagem | _Test Bed_ A | _Test Bed_ B | _Test Bed_ C | Total  |
| --------- | ------------ | ------------ | ------------ | ------ |
| LLM4AD    | 8,894        | 20,868       | 3,779        | 11,072 |
| ALNS      | 4,421        | 13,077       | 3,696        | 6,997  |
| Gurobi    | 7,250        | 3,890        | −0,005       | 3,710  |
| CPLEX¹    | 19,078       | 5,428        | 0,040        | 7,508  |

¹ O CPLEX não obteve solução em 33 instâncias; os valores consideram as 412 instâncias com
solução.

## Licença

Distribuído sob a licença MIT. Consulte `LICENSE`.

## Referências

- Avella, P.; Boccia, M.; Sforza, A.; Vasil'ev, I. (2009). An effective heuristic for
  large-scale capacitated facility location problems. _Journal of Heuristics_, 15(6),
  597–615.
- Feng, S.; Sun, W.; Li, S.; Talwalkar, A.; Yang, Y. (2026). FrontierCO: Real-World and
  Large-Scale Evaluation of Machine Learning Solvers for Combinatorial Optimization.
  _ICLR 2026_.
- Guastaroba, G.; Speranza, M. G. (2012). Kernel search for the capacitated facility
  location problem. _Journal of Heuristics_.
- Liu, F. et al. (2026). LLM4AD: A Platform for Algorithm Design with Large Language Model.
  arXiv:2412.17287.
