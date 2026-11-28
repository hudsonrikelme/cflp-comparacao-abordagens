# LLM4AD — geração automática de heurísticas para o CFLP

Geração de uma heurística construtiva para o _Capacitated Facility Location Problem_ (CFLP)
com o método EoH (_Evolution of Heuristics_) da plataforma LLM4AD (Liu et al., 2026), e
avaliação da heurística gerada nas 445 instâncias dos _Test Beds_ A, B e C.

## Conteúdo

| Caminho                                                         | Descrição                                                                                                     |
| --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `run_experimento.ipynb`                                         | Configuração e execução da busca com o EoH                                                                    |
| `run/cflp_full_construct/`                                      | Tarefa criada para o CFLP clássico: descrição do problema, programa-modelo, gerador de instâncias e avaliação |
| `run/chamadas_runluna.jsonl`                                    | Registro das chamadas ao modelo na execução final (duração e tokens)                                          |
| `run/heuristica_gerada/pypy/heuristica.py`                      | Heurística vencedora (amostra 195 da execução final), em Python                                               |
| `run/heuristica_gerada/c++/experimento.cpp`                     | Tradução da heurística vencedora para C++, executada nas 445 instâncias                                       |
| `run/heuristica_gerada/c++/resultados_sint_{A,B,C}.{csv,jsonl}` | Resultados por instância                                                                                      |
| `run/heuristica_gerada/pypy/teste_pypy.py`                      | Teste de viabilidade do Python (PyPy) nas instâncias de larga escala                                          |

## Tarefa

A tarefa `cflp_full_construct` substitui a tarefa nativa `cflp_construct`, que trata a
variante com atribuição única (SSCFLP) e não considera os custos de abertura.

| Item            | Tarefa nativa            | `cflp_full_construct`                                          |
| --------------- | ------------------------ | -------------------------------------------------------------- |
| Função objetivo | Custo de atribuição      | $\sum_i \sum_j c_{ij} x_{ij} + \sum_j f_j y_j$                 |
| Alocação        | Cliente inteiro (SSCFLP) | Fracionada                                                     |
| Aptidão         | Custo médio              | Custo total médio nas instâncias de treino, com sinal negativo |

A cada passo, a heurística escolhe um par (cliente, instalação), e o simulador envia o mínimo
entre a demanda restante e a capacidade restante, cobrando o custo fixo na primeira utilização
da instalação. Heurísticas que falham em qualquer instância são descartadas.

## Instâncias de treino

Dezesseis instâncias sintéticas de 50 instalações e 50 clientes, uma para cada combinação de:

- razão entre capacidade total e demanda total: 1,1; 1,5; 2,0; 4,0;
- peso do custo de abertura: 0,25; 0,5; 1,0; 2,0.

Semente do gerador: 2024.

## Configuração

| Parâmetro                                 | Valor                        |
| ----------------------------------------- | ---------------------------- |
| Modelo                                    | GPT-5.6-Luna (API da OpenAI) |
| Método de busca                           | EoH                          |
| Amostras (`max_sample_nums`)              | 250                          |
| Gerações (`max_generations`)              | 20                           |
| População (`pop_size`)                    | 10                           |
| Processos de requisição (`num_samplers`)  | 4                            |
| Processos de avaliação (`num_evaluators`) | 4                            |
| Tempo limite por avaliação                | 60 s                         |

## Reprodução

### Busca da heurística

1. Clone a plataforma e instale as dependências:
   ```bash
   git clone https://github.com/Optima-CityU/llm4ad.git
   pip install -r llm4ad/requirements.txt
   ```
2. Copie `run/cflp_full_construct/` para `llm4ad/llm4ad/task/optimization/`.
3. Defina a chave da API na variável de ambiente `OPENAI_API_KEY`.
4. Execute `run_experimento.ipynb`.

Como as respostas do modelo não são determinísticas, uma nova execução pode gerar uma
heurística diferente.

### Avaliação nas 445 instâncias

```bash
g++ -std=c++11 -O3 -ffp-contract=off -march=native -o experimento experimento.cpp -lpthread
./experimento <raiz-das-instancias> 300 1
```

Execute a partir de `run/heuristica_gerada/c++/`, pois o programa lê os valores de
referência de `../../../../bks_cflp.csv`. A pasta `<raiz-das-instancias>` deve conter
`Avella/Test bedA`, `Avella/Test bedB` e `Guastaroba`.

## Teste de viabilidade em Python

Antes da avaliação em C++, a heurística foi executada em Python, com o interpretador PyPy,
em uma instância de cada grupo do _Test Bed_ A (`run/heuristica_gerada/pypy/`). Em todas, o
tempo limite de 300 s foi atingido antes de a demanda ser atendida:

| Instância    | Demanda atendida em 300 s | Passos por segundo |
| ------------ | ------------------------- | ------------------ |
| p1000-1000-1 | 12,5%                     | 0,58               |
| p1200-3000-1 | 1,1%                      | 0,13               |
| p2000-2000-1 | 1,3%                      | 0,11               |
| p800-4400-1  | 1,0%                      | 0,16               |
| p1000-4000-1 | 1,1%                      | 0,12               |

Por isso, a avaliação nas 445 instâncias foi feita com a tradução da heurística para C++.
Esse teste não calcula gap, pois nenhuma solução completa foi obtida.

## Valores de referência

O gap registrado em `resultados_sint_*` é calculado em relação à BKS de `../bks_cflp.csv`:
o menor valor entre `bks` e `bks_atualizada`.

## Referência

- Liu, F. et al. (2026). LLM4AD: A Platform for Algorithm Design with Large Language Model.
  arXiv:2412.17287.
