# Configuração automática do ALNS (irace)

Cenário de configuração automática dos parâmetros do ALNS para o CFLP. Cada solução é
avaliada de forma exata, resolvendo a alocação dos clientes como um problema de fluxo de
custo mínimo (_network simplex_).

## Conteúdo

| Arquivo                                         | Descrição                                                         |
| ----------------------------------------------- | ----------------------------------------------------------------- |
| `alns_cflp.py`                                  | Núcleo do ALNS, compartilhado com `../ALNSExperimentoFluxo.ipynb` |
| `target-runner.py`                              | Execução de uma configuração em uma instância, chamada pelo irace |
| `scenario.txt`                                  | Cenário do irace                                                  |
| `parameters.txt`                                | Espaço de configuração                                            |
| `instancias-treino.txt`, `instancias-teste.txt` | Instâncias de treino e de teste                                   |
| `preparar_irace.py`                             | Divisão entre treino e teste                                      |
| `verificar_equivalencia.py`                     | Verificação de equivalência entre o núcleo e o caderno            |
| `extrair_configuracao.R`                        | Extração da configuração final                                    |
| `calibracao_alns_fluxo.json`                    | Teto de iterações por _Test Bed_, grupo e razão de capacidade     |
| `configuracao_irace.json`                       | Configuração final                                                |
| `execucao/irace.Rdata`                          | Registro da execução do irace                                     |

## Cenário

| Item               | Valor            |
| ------------------ | ---------------- |
| Orçamento          | 300 experimentos |
| Tempo por execução | 60 s             |
| Semente            | 42               |

O teto de iterações de cada instância é o valor calibrado para 300 s, reescalado por
`LIMITE_S / 300`.

## Resultado

| Parâmetro                      | Intervalo                                 | Configuração final (ID 32) |
| ------------------------------ | ----------------------------------------- | -------------------------- |
| Grau de destruição             | [0,005; 0,300]                            | 0,0357                     |
| Fator de decaimento            | [0,50; 0,99]                              | 0,9517                     |
| Patamar de temperatura (log₁₀) | [−5,0; −1,0]                              | −3,5405                    |
| Pontuações da roleta           | 25/15/8/1, 33/9/13/0, 25/5/1/0, 5/2/1/0.5 | 25/15/8/1                  |

## Reprodução

Os arquivos de calibração e de configuração final já estão incluídos. Para refazer a
configuração:

```bash
echo <raiz-das-instancias> > raiz.txt
pip install numpy scipy POT numba alns
Rscript -e "install.packages('irace')"

python preparar_irace.py "<raiz-das-instancias>"
python verificar_equivalencia.py "<raiz-das-instancias>"

mkdir execucao
Rscript -e "irace::irace_cmdline(c('--scenario','scenario.txt'))"   # ~5 h
Rscript extrair_configuracao.R
```

Se o arquivo `target-runner-erros.log` for gerado, consulte-o antes de usar a configuração.
