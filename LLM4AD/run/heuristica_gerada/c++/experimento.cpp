// Compilar:
//     g++ -std=c++11 -O3 -ffp-contract=off -march=native -o experimento experimento.cpp -lpthread
// Execução:
//     ./experimento <raiz> [limite_s] [threads]
//     ./experimento "/mnt/d/IFNMG/TCC/CFLP/BasedeDados" 300 1

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

// Listagem de pastas sem <filesystem>, que so existe no GCC 8 em diante.
// dirent.h e sys/stat.h estao presentes tanto no Linux quanto no MinGW.
#include <dirent.h>
#include <sys/stat.h>
#include <sys/types.h>

// Compilar com -DSEM_THREADS em compilador sem suporte a std::thread (MinGW no
// modelo win32, por exemplo). Nesse caso roda em uma thread so.
#ifndef SEM_THREADS
#include <atomic>
#include <mutex>
#include <thread>
#endif

#ifdef SEM_THREADS
// substitutos de mesma forma de uso, para o resto do codigo nao mudar
namespace umasoth
{
    struct mutex
    {
    };
    template <class M>
    struct lock_guard
    {
        explicit lock_guard(M &) {}
    };
    template <class T>
    struct atomic
    {
        T v;
        atomic() : v(T()) {}
        explicit atomic(T inicial) : v(inicial) {}
        T fetch_add(T passo)
        {
            const T antigo = v;
            v += passo;
            return antigo;
        }
        T operator++() { return ++v; }
        operator T() const { return v; }
    };
} // namespace umasoth
typedef umasoth::mutex Trava;
#define GUARDA(nome, trava) umasoth::lock_guard<Trava> nome(trava)
#define ATOMICO umasoth::atomic
#else
typedef std::mutex Trava;
#define GUARDA(nome, trava) std::lock_guard<Trava> nome(trava)
#define ATOMICO std::atomic
#endif

#ifdef _WIN32
static const char SEP = '\\';
#else
static const char SEP = '/';
#endif

// --------------------------------------------------- caminhos e pastas

static std::string juntar(const std::string &base, const std::string &nome)
{
    if (base.empty())
        return nome;
    const char ultimo = base[base.size() - 1];
    if (ultimo == '/' || ultimo == '\\')
        return base + nome;
    return base + SEP + nome;
}

static bool eh_diretorio(const std::string &caminho)
{
    struct stat info;
    if (stat(caminho.c_str(), &info) != 0)
        return false;
    return (info.st_mode & S_IFDIR) != 0;
}

static bool eh_arquivo(const std::string &caminho)
{
    struct stat info;
    if (stat(caminho.c_str(), &info) != 0)
        return false;
    return (info.st_mode & S_IFREG) != 0;
}

// nomes das entradas de uma pasta, fora "." e ".."
static std::vector<std::string> listar_pasta(const std::string &caminho)
{
    std::vector<std::string> nomes;
    DIR *pasta = opendir(caminho.c_str());
    if (pasta == NULL)
        return nomes;
    for (struct dirent *entrada = readdir(pasta); entrada != NULL; entrada = readdir(pasta))
    {
        const std::string nome = entrada->d_name;
        if (nome != "." && nome != "..")
            nomes.push_back(nome);
    }
    closedir(pasta);
    return nomes;
}

// Trabalho estimado de uma instancia a partir do nome do grupo ("p800-4400" ->
// 800 instalacoes, 4400 clientes). A construcao da n+m passos e cada passo
// varre os clientes que faltam contra as instalacoes com capacidade, logo o
// custo cresce com (n+m)*n*m. Serve so para ordenar: processar os grupos leves
// primeiro da resultado utilizavel em minutos em vez de meia hora.
static double peso_do_grupo(const std::string &grupo)
{
    const size_t traco = grupo.find('-');
    if (traco == std::string::npos || grupo.size() < 2)
        return 0.0;
    const double m = std::atof(grupo.c_str() + 1);         // |J|
    const double n = std::atof(grupo.c_str() + traco + 1); // |I|
    if (m <= 0.0 || n <= 0.0)
        return 0.0;
    return (n + m) * n * m;
}

static bool termina_em_plc(const std::string &nome)
{
    if (nome.size() < 4)
        return false;
    std::string ext = nome.substr(nome.size() - 4);
    std::transform(ext.begin(), ext.end(), ext.begin(), ::tolower);
    return ext == ".plc";
}

static std::string sem_extensao(const std::string &nome)
{
    const size_t ponto = nome.rfind('.');
    return (ponto == std::string::npos) ? nome : nome.substr(0, ponto);
}

static const double EPS = 1e-9;
static const double LIMITE_METODOLOGIA = 300.0;

// de quantas em quantas instancias concluidas os .csv sao regravados
static const size_t INTERVALO_CSV = 10;

// Ordem usada so para instancias que nao aparecem nas tabelas de referencia.
// Quando a instancia esta na tabela, a ordem vem da propria linha do csv.
static const std::vector<std::string> ORDEM = {
    "p800-4400", "p1000-1000", "p1000-4000", "p1200-3000", "p2000-2000"};

static const std::vector<std::string> BEDS = {"A", "B", "C"};

// --ordem-csv faz o processamento seguir a ordem das tabelas de referencia;
// o padrao e processar os grupos mais leves primeiro
static bool ORDEM_DO_CSV = false;

struct Instancia
{
    std::string nome;  // p1000-1000-1
    std::string bed;   // A, B ou C
    std::string grupo; // p1000-1000
    std::string arquivo;
    int numero = 0;    // sufixo numerico
    int ordem = 0;     // posicao na tabela de referencia (ordem do csv de saida)
    double peso = 0.0; // trabalho estimado, para processar os leves primeiro
};

struct Dados
{
    int m = 0;                       // instalacoes
    int n = 0;                       // clientes
    std::vector<double> demandas;    // n
    std::vector<double> capacidades; // m
    std::vector<double> fixos;       // m
    std::vector<double> custos;      // n * m, TRANSPOSTA: custos[i*m + f]
};

struct Resultado
{
    std::string status = "concluida";
    bool concluiu_em_300s = false;
    double tempo_leitura = 0.0;
    double tempo_construcao = 0.0;
    long long passos = 0;
    double demanda_atendida_fracao = 0.0;
    double custo_envio = 0.0;
    double custo_fixo = 0.0;
    double custo_total = 0.0;
    int instalacoes_abertas = 0;
    int clientes_fracionados = 0;
    bool capacidade_respeitada = true;
    std::string erro;
};

// ----------------------------------------------------- tabelas de referencia

// Uma linha de Test BedA.csv / Test BedB.csv / Test BedC.csv.
//
// A coluna do valor de referencia e a que tem "B-KS" no cabecalho. Nos beds A e
// B ela se chama "zUB (B-KS)"; no bed C, "zLB (B-KS)". O nome da coluna fica
// guardado e vai para o .csv de saida, para o texto nao confundir as duas.
// Valores marcados "***" na fonte ficam sem referencia e sem gap.
struct Referencia
{
    std::string texto; // valor como esta no arquivo, sem reescrever
    double valor = 0.0;
    bool tem_valor = false;
    std::string ratio;  // coluna presente so no bed C
    std::string coluna; // cabecalho da coluna usada
    int ordem = 0;      // numero da linha no arquivo
};

// chave: "A/p800-4400-1"
static std::map<std::string, Referencia> REFERENCIAS;

static std::string sem_espacos(const std::string &s)
{
    size_t i = 0, j = s.size();
    while (i < j && (s[i] == ' ' || s[i] == '\t' || s[i] == '\r' || s[i] == '\n'))
        ++i;
    while (j > i && (s[j - 1] == ' ' || s[j - 1] == '\t' || s[j - 1] == '\r' || s[j - 1] == '\n'))
        --j;
    return s.substr(i, j - i);
}

// getline que tolera arquivos gravados no Windows: tira o \r do fim, para uma
// linha escrita em \r\n e lida no Linux nao parecer truncada.
static bool ler_linha(std::istream &entrada, std::string &linha)
{
    if (!std::getline(entrada, linha))
        return false;
    while (!linha.empty() && (linha.back() == '\r' || linha.back() == '\n'))
        linha.pop_back();
    return true;
}

static std::vector<std::string> separar(const std::string &linha, char sep)
{
    std::vector<std::string> campos;
    std::string atual;
    for (char c : linha)
    {
        if (c == sep)
        {
            campos.push_back(sem_espacos(atual));
            atual.clear();
        }
        else
            atual.push_back(c);
    }
    campos.push_back(sem_espacos(atual));
    return campos;
}

// Arquivo com os valores de referencia (BKS) adotados no trabalho, na raiz do
// repositorio. O caminho e relativo a pasta de onde o programa e executado.
static const std::string ARQUIVO_BKS = "../../../../bks_cflp.csv";

// Separa uma linha de csv respeitando campos entre aspas, que podem conter virgulas.
static std::vector<std::string> separar_csv(const std::string &linha)
{
    std::vector<std::string> campos;
    std::string atual;
    bool entre_aspas = false;
    for (size_t k = 0; k < linha.size(); ++k)
    {
        const char c = linha[k];
        if (c == '"')
        {
            if (entre_aspas && k + 1 < linha.size() && linha[k + 1] == '"')
            {
                atual.push_back('"');
                ++k;
            }
            else
                entre_aspas = !entre_aspas;
        }
        else if (c == ',' && !entre_aspas)
        {
            campos.push_back(sem_espacos(atual));
            atual.clear();
        }
        else
            atual.push_back(c);
    }
    campos.push_back(sem_espacos(atual));
    return campos;
}

// Le as referencias de um bed em bks_cflp.csv. A BKS de cada instancia e o menor
// valor entre as colunas bks e bks_atualizada. Devolve quantas linhas foram lidas.
// O parametro raiz e mantido para nao alterar as chamadas.
static size_t carregar_referencia_do_bed(const std::string &raiz, const std::string &bed)
{
    (void)raiz;
    std::ifstream arquivo(ARQUIVO_BKS);
    if (!arquivo.is_open())
    {
        std::cerr << "aviso: " << ARQUIVO_BKS << " nao encontrado; o bed " << bed
                  << " sai sem gap\n";
        return 0;
    }

    std::string cabecalho;
    if (!ler_linha(arquivo, cabecalho))
        return 0;
    // remove o marcador BOM, se o arquivo tiver sido salvo com ele
    if (cabecalho.size() >= 3 && cabecalho.compare(0, 3, "\xEF\xBB\xBF") == 0)
        cabecalho.erase(0, 3);
    const std::vector<std::string> colunas = separar_csv(cabecalho);

    int col_bed = -1, col_inst = -1, col_ratio = -1, col_bks = -1, col_atual = -1;
    for (size_t k = 0; k < colunas.size(); ++k)
    {
        if (colunas[k] == "test_bed")
            col_bed = static_cast<int>(k);
        if (colunas[k] == "instancia")
            col_inst = static_cast<int>(k);
        if (colunas[k] == "ratio")
            col_ratio = static_cast<int>(k);
        if (colunas[k] == "bks")
            col_bks = static_cast<int>(k);
        if (colunas[k] == "bks_atualizada")
            col_atual = static_cast<int>(k);
    }
    if (col_bed < 0 || col_inst < 0 || col_bks < 0 || col_atual < 0)
    {
        std::cerr << "aviso: " << ARQUIVO_BKS << " sem as colunas esperadas\n";
        return 0;
    }

    size_t aproveitadas = 0;
    int linha_numero = 0;
    std::string linha;
    while (ler_linha(arquivo, linha))
    {
        const std::vector<std::string> campos = separar_csv(linha);
        if (static_cast<int>(campos.size()) <= col_atual || campos[col_bed] != bed)
            continue;

        Referencia ref;
        ref.ordem = ++linha_numero;
        ref.coluna = "min(bks; bks_atualizada)"; // sem virgula: o campo vai para o csv
        if (col_ratio >= 0)
            ref.ratio = campos[col_ratio];
        for (int col : {col_bks, col_atual})
        {
            const std::string &texto = campos[col];
            if (texto.empty())
                continue;
            const double valor = std::strtod(texto.c_str(), nullptr);
            if (valor > 0.0 && (!ref.tem_valor || valor < ref.valor))
            {
                ref.valor = valor;
                ref.texto = texto;
                ref.tem_valor = true;
            }
        }

        REFERENCIAS[bed + "/" + campos[col_inst]] = ref;
        ++aproveitadas;
    }
    return aproveitadas;
}

static const Referencia *referencia_de(const std::string &bed, const std::string &nome)
{
    auto it = REFERENCIAS.find(bed + "/" + nome);
    return (it == REFERENCIAS.end()) ? nullptr : &it->second;
}

// --------------------------------------------------------------------- leitura

// Conta valores separados por espaco em branco, sem converte-los.
static size_t contar_tokens(const std::string &texto)
{
    size_t total = 0;
    bool dentro = false;
    for (char c : texto)
    {
        bool branco = (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v');
        if (!branco && !dentro)
        {
            ++total;
            dentro = true;
        }
        else if (branco)
        {
            dentro = false;
        }
    }
    return total;
}

// Formato documentado por Avella et al. (2009) e por Guastaroba e Speranza (2012):
//
//     m n              instalacoes, clientes
//     d_1 ... d_n      demanda de cada cliente
//     u_1 ... u_m      capacidade de cada instalacao
//     f_1 ... f_m      custo fixo de abertura
//     c_11 ... c_1n    custo de UMA unidade, uma linha por instalacao
//     ...
//     c_m1 ... c_mn
//
// Os arquivos de Avella, porem, trazem o numero de clientes primeiro, ao
// contrario do que o README deles afirma. A ordem e descoberta conferindo qual
// das duas hipoteses fecha a contagem total de valores do arquivo. Em
// instancias quadradas as duas coincidem e a questao nao se coloca.
static Dados ler_instancia(const std::string &caminho)
{
    std::ifstream arquivo(caminho, std::ios::binary);
    if (!arquivo)
        throw std::runtime_error("nao foi possivel abrir o arquivo");

    std::string texto((std::istreambuf_iterator<char>(arquivo)),
                      std::istreambuf_iterator<char>());
    arquivo.close();

    const size_t total = contar_tokens(texto);
    if (total < 2)
        throw std::runtime_error("arquivo vazio ou truncado");

    const char *p = texto.c_str();
    char *fim = nullptr;
    const long long a = static_cast<long long>(std::strtod(p, &fim));
    p = fim;
    const long long b = static_cast<long long>(std::strtod(p, &fim));
    p = fim;

    long long m = 0, n = 0;
    if (total == static_cast<size_t>(2 + b + 2 * a + a * b))
    {
        m = a;
        n = b;
    }
    else if (total == static_cast<size_t>(2 + a + 2 * b + a * b))
    {
        m = b;
        n = a;
    }
    else
    {
        std::ostringstream erro;
        erro << "arquivo com " << total << " valores; nao corresponde a "
             << a << " x " << b << " em nenhuma das duas ordens possiveis";
        throw std::runtime_error(erro.str());
    }

    Dados d;
    d.m = static_cast<int>(m);
    d.n = static_cast<int>(n);
    d.demandas.resize(n);
    d.capacidades.resize(m);
    d.fixos.resize(m);
    d.custos.resize(static_cast<size_t>(m) * static_cast<size_t>(n));

    for (long long i = 0; i < n; ++i)
    {
        d.demandas[i] = std::strtod(p, &fim);
        p = fim;
    }
    for (long long f = 0; f < m; ++f)
    {
        d.capacidades[f] = std::strtod(p, &fim);
        p = fim;
    }
    for (long long f = 0; f < m; ++f)
    {
        d.fixos[f] = std::strtod(p, &fim);
        p = fim;
    }

    // o arquivo traz uma linha por instalacao; guardamos transposto, de modo
    // que os custos de um mesmo cliente fiquem contiguos na memoria
    for (long long f = 0; f < m; ++f)
    {
        for (long long i = 0; i < n; ++i)
        {
            d.custos[static_cast<size_t>(i) * m + f] = std::strtod(p, &fim);
            p = fim;
        }
    }
    return d;
}

// ------------------------------------------------------------------ heuristica

// Traducao da funcao select_next_assignment gerada pelo modelo (gpt-5.6-luna,
// evoluida nas instancias sinteticas, amostra 195, score -6844,1875).
//
// A cada passo a heuristica faz tres coisas:
//
//   1. Amortiza o custo de abertura de cada instalacao ainda fechada pelo
//      volume que ela poderia levar, limitado pela demanda que falta, e soma
//      essa parcela ao custo unitario, formando o "custo aterrado". Diferente
//      da heuristica anterior, a amortizacao usa o volume previsto da
//      instalacao e nao o envio imediato daquele cliente, logo a parcela e a
//      mesma para todos os clientes naquele passo.
//
//   2. Para cada cliente, encontra a melhor instalacao por custo aterrado e
//      mede o arrependimento relativo, ou seja, a distancia para a segunda
//      melhor dividida pelo proprio custo.
//
//   3. Da prioridade ao cliente que combina poucas alternativas, fatia grande
//      da demanda restante e arrependimento alto, e o atende na sua melhor
//      instalacao. A prioridade e
//
//          2 / numero_de_opcoes + demanda/demanda_total + arrependimento
//
// A ordem das operacoes de ponto flutuante reproduz a do codigo original. As
// duas simplificacoes abaixo sao algebricamente exatas, nao aproximacoes:
//
//   - O original ordena as opcoes de cada cliente e usa apenas as duas
//     primeiras. Aqui as duas menores saem de uma varredura. A chave de
//     ordenacao termina no indice da instalacao, que e unico, logo a ordem e
//     total e as duas menores sao exatamente as mesmas.
//
//   - A lista de opcoes de um cliente tem sempre uma entrada por instalacao
//     viavel: o envio e min(demanda, capacidade) com os dois positivos, entao
//     nunca cai no descarte. Por isso 1/numero_de_opcoes vale 1/F para todo
//     cliente e e calculado uma vez por passo.

struct Escolha
{
    int cliente;
    int instalacao;
    bool achou;
};

// Chave de ordenacao das opcoes de um cliente, como no original:
// (custo aterrado, custo unitario, -ajuste de demanda, -ajuste de capacidade,
//  instalacao)
struct OpcaoSint
{
    double aterrado;
    double unitario;
    double menos_ajuste_demanda;
    double menos_ajuste_capacidade;
    int instalacao;
    bool valida;
};

static bool opcao_menor(const OpcaoSint &a, const OpcaoSint &b)
{
    if (a.aterrado != b.aterrado)
        return a.aterrado < b.aterrado;
    if (a.unitario != b.unitario)
        return a.unitario < b.unitario;
    if (a.menos_ajuste_demanda != b.menos_ajuste_demanda)
        return a.menos_ajuste_demanda < b.menos_ajuste_demanda;
    if (a.menos_ajuste_capacidade != b.menos_ajuste_capacidade)
        return a.menos_ajuste_capacidade < b.menos_ajuste_capacidade;
    return a.instalacao < b.instalacao;
}

// Chave do registro de cada cliente, como no original:
// (-prioridade, melhor custo, -ajuste de demanda, -ajuste de capacidade,
//  custo unitario, instalacao, cliente)
struct RegistroSint
{
    double menos_prioridade;
    double melhor_custo;
    double menos_ajuste_demanda;
    double menos_ajuste_capacidade;
    double unitario;
    int instalacao;
    int cliente;
};

static bool registro_menor(const RegistroSint &a, const RegistroSint &b)
{
    if (a.menos_prioridade != b.menos_prioridade)
        return a.menos_prioridade < b.menos_prioridade;
    if (a.melhor_custo != b.melhor_custo)
        return a.melhor_custo < b.melhor_custo;
    if (a.menos_ajuste_demanda != b.menos_ajuste_demanda)
        return a.menos_ajuste_demanda < b.menos_ajuste_demanda;
    if (a.menos_ajuste_capacidade != b.menos_ajuste_capacidade)
        return a.menos_ajuste_capacidade < b.menos_ajuste_capacidade;
    if (a.unitario != b.unitario)
        return a.unitario < b.unitario;
    if (a.instalacao != b.instalacao)
        return a.instalacao < b.instalacao;
    return a.cliente < b.cliente;
}

static Escolha select_next_assignment(const std::vector<int> &remaining_customers,
                                      const std::vector<double> &remaining_capacities,
                                      const std::vector<double> &customer_demands,
                                      const std::vector<double> &assignment_costs,
                                      const std::vector<double> &facility_opening_costs,
                                      const std::vector<char> &open_facilities,
                                      const std::vector<int> &viaveis,
                                      int m,
                                      std::vector<double> &parcela_abertura)
{
    Escolha melhor;
    melhor.cliente = -1;
    melhor.instalacao = -1;
    melhor.achou = false;

    const size_t F = viaveis.size();
    const size_t C = remaining_customers.size();
    if (F == 0 || C == 0)
        return melhor;

    // demanda que ainda falta, somada na ordem dos clientes restantes
    double soma = 0.0;
    for (size_t ic = 0; ic < C; ++ic)
        soma += customer_demands[remaining_customers[ic]];
    const double demanda_total = (soma > 1.0) ? soma : 1.0;

    // custo de abertura amortizado pelo volume previsto da instalacao
    parcela_abertura.assign(F, 0.0);
    for (size_t jf = 0; jf < F; ++jf)
    {
        const int f = viaveis[jf];
        if (open_facilities[f])
            continue;
        const double capacidade = remaining_capacities[f];
        const double volume = (demanda_total < capacidade) ? demanda_total : capacidade;
        const double previsto = (volume > 1.0) ? volume : 1.0;
        parcela_abertura[jf] = facility_opening_costs[f] / previsto;
    }

    // 1 / numero de opcoes; vale o mesmo para todo cliente, ver o comentario
    // no alto desta secao
    const double pressao = 1.0 / static_cast<double>(F);

    RegistroSint melhor_registro;
    bool tem_registro = false;

    for (size_t ic = 0; ic < C; ++ic)
    {
        const int cliente = remaining_customers[ic];
        const double demanda = customer_demands[cliente];
        const double *linha = &assignment_costs[static_cast<size_t>(cliente) * m];
        const double divisor_demanda = (demanda > 1.0) ? demanda : 1.0;

        // duas menores opcoes pela chave lexicografica
        OpcaoSint primeira, segunda;
        primeira.valida = false;
        segunda.valida = false;

        for (size_t jf = 0; jf < F; ++jf)
        {
            const int f = viaveis[jf];
            const double capacidade = remaining_capacities[f];
            const double envio = (demanda < capacidade) ? demanda : capacidade;
            if (envio <= 0.0)
                continue;

            const double divisor_capacidade = (capacidade > 1.0) ? capacidade : 1.0;

            OpcaoSint o;
            o.unitario = linha[f];
            o.aterrado = o.unitario + parcela_abertura[jf];
            o.menos_ajuste_demanda = -(envio / divisor_demanda);
            o.menos_ajuste_capacidade = -(envio / divisor_capacidade);
            o.instalacao = f;
            o.valida = true;

            if (!primeira.valida || opcao_menor(o, primeira))
            {
                segunda = primeira;
                primeira = o;
            }
            else if (!segunda.valida || opcao_menor(o, segunda))
            {
                segunda = o;
            }
        }

        if (!primeira.valida)
            continue;

        double arrependimento_relativo;
        if (segunda.valida)
        {
            const double diferenca = segunda.aterrado - primeira.aterrado;
            const double arrependimento = (diferenca > 0.0) ? diferenca : 0.0;
            const double base = std::fabs(primeira.aterrado);
            arrependimento_relativo = arrependimento / ((base > 1.0) ? base : 1.0);
        }
        else
        {
            // cliente com uma unica opcao: o original atribui 1,0 direto
            arrependimento_relativo = 1.0;
        }

        const double urgencia = demanda / demanda_total;
        const double prioridade = 2.0 * pressao + urgencia + arrependimento_relativo;

        RegistroSint r;
        r.menos_prioridade = -prioridade;
        r.melhor_custo = primeira.aterrado;
        r.menos_ajuste_demanda = primeira.menos_ajuste_demanda;
        r.menos_ajuste_capacidade = primeira.menos_ajuste_capacidade;
        r.unitario = primeira.unitario;
        r.instalacao = primeira.instalacao;
        r.cliente = cliente;

        if (!tem_registro || registro_menor(r, melhor_registro))
        {
            tem_registro = true;
            melhor_registro = r;
            melhor.achou = true;
            melhor.cliente = cliente;
            melhor.instalacao = primeira.instalacao;
        }
    }

    return melhor;
}

// ------------------------------------------------------------------ construcao

// Mesmo simulador usado pelo avaliador do LLM4AD durante a evolucao: a cada
// passo a heuristica escolhe um par (cliente, instalacao) e enviamos
// min(demanda que falta, capacidade que sobra). O custo fixo de uma instalacao
// entra na conta na primeira vez que ela e usada.
static void construir(const Dados &d, double limite, Resultado &r)
{
    const int m = d.m, n = d.n;

    std::vector<double> demanda = d.demandas;
    std::vector<double> capacidade = d.capacidades;
    std::vector<char> aberta(m, 0);
    std::vector<int> envios_por_cliente(n, 0);
    std::vector<int> restantes, viaveis;
    restantes.reserve(n);
    viaveis.reserve(m);
    std::vector<double> parcela_abertura;
    parcela_abertura.reserve(m);

    double demanda_total = 0.0;
    for (int i = 0; i < n; ++i)
        demanda_total += d.demandas[i];
    double falta = demanda_total;

    const auto inicio = std::chrono::steady_clock::now();
    auto decorrido = [&]()
    {
        return std::chrono::duration<double>(std::chrono::steady_clock::now() - inicio).count();
    };

    const long long teto_passos = static_cast<long long>(n) + m + 10;

    while (falta > EPS)
    {
        if (decorrido() > limite)
        {
            r.status = "tempo_excedido";
            break;
        }
        if (r.passos >= teto_passos)
        {
            r.status = "limite_de_passos";
            break;
        }

        restantes.clear();
        for (int i = 0; i < n; ++i)
            if (demanda[i] > EPS)
                restantes.push_back(i);

        viaveis.clear();
        for (int f = 0; f < m; ++f)
            if (capacidade[f] > 0.0)
                viaveis.push_back(f);

        const Escolha e = select_next_assignment(restantes, capacidade, demanda,
                                                 d.custos, d.fixos, aberta, viaveis, m,
                                                 parcela_abertura);
        if (!e.achou)
        {
            r.status = "sem_par_viavel";
            break;
        }

        const double quantidade = (demanda[e.cliente] < capacidade[e.instalacao])
                                      ? demanda[e.cliente]
                                      : capacidade[e.instalacao];
        if (quantidade <= EPS)
        {
            r.status = "envio_nulo";
            break;
        }

        if (!aberta[e.instalacao])
        {
            aberta[e.instalacao] = 1;
            r.custo_fixo += d.fixos[e.instalacao];
        }
        r.custo_envio += d.custos[static_cast<size_t>(e.cliente) * m + e.instalacao] * quantidade;

        demanda[e.cliente] -= quantidade;
        capacidade[e.instalacao] -= quantidade;
        envios_por_cliente[e.cliente] += 1;
        falta -= quantidade;
        r.passos += 1;
    }

    r.tempo_construcao = decorrido();
    r.demanda_atendida_fracao = 1.0 - falta / demanda_total;
    r.custo_total = r.custo_envio + r.custo_fixo;
    r.concluiu_em_300s = (r.status == "concluida" && r.tempo_construcao <= LIMITE_METODOLOGIA);

    r.instalacoes_abertas = 0;
    for (int f = 0; f < m; ++f)
        if (aberta[f])
            ++r.instalacoes_abertas;
    r.clientes_fracionados = 0;
    for (int i = 0; i < n; ++i)
        if (envios_por_cliente[i] > 1)
            ++r.clientes_fracionados;
    r.capacidade_respeitada = true;
    for (int f = 0; f < m; ++f)
        if (capacidade[f] < -1e-6)
            r.capacidade_respeitada = false;
}

// ----------------------------------------------------------------- instancias

static std::vector<Instancia> listar(const std::string &raiz)
{
    std::vector<std::pair<std::string, std::string>> pastas;
    pastas.push_back(std::make_pair(std::string("A"),
                                    juntar(juntar(raiz, "Avella"), "Test bedA")));
    pastas.push_back(std::make_pair(std::string("B"),
                                    juntar(juntar(raiz, "Avella"), "Test bedB")));
    pastas.push_back(std::make_pair(std::string("C"), juntar(raiz, "Guastaroba")));

    std::vector<Instancia> lista;
    for (size_t p = 0; p < pastas.size(); ++p)
    {
        const std::string bed = pastas[p].first;
        const std::string pasta = pastas[p].second;
        if (!eh_diretorio(pasta))
        {
            std::cerr << "aviso: pasta do bed " << bed << " nao encontrada em:\n"
                      << "       " << pasta << "\n";
            continue;
        }

        const std::vector<std::string> subpastas = listar_pasta(pasta);
        for (size_t k = 0; k < subpastas.size(); ++k)
        {
            const std::string nome_pasta = subpastas[k];
            const std::string caminho_sub = juntar(pasta, nome_pasta);
            if (!eh_diretorio(caminho_sub))
                continue;
            const size_t traco = nome_pasta.find('-');
            if (traco == std::string::npos)
                continue;
            const std::string grupo = "p" + nome_pasta.substr(traco + 1);

            const std::vector<std::string> arquivos = listar_pasta(caminho_sub);
            for (size_t a = 0; a < arquivos.size(); ++a)
            {
                const std::string nome_arquivo = arquivos[a];
                if (!termina_em_plc(nome_arquivo))
                    continue;
                const std::string caminho_arquivo = juntar(caminho_sub, nome_arquivo);
                if (!eh_arquivo(caminho_arquivo))
                    continue;

                Instancia inst;
                inst.nome = sem_extensao(nome_arquivo);
                inst.bed = bed;
                inst.grupo = grupo;
                inst.arquivo = caminho_arquivo;
                const size_t ultimo = inst.nome.rfind('-');
                inst.numero = (ultimo == std::string::npos)
                                  ? 0
                                  : std::atoi(inst.nome.c_str() + ultimo + 1);
                inst.peso = peso_do_grupo(grupo);

                // a ordem sai da tabela de referencia; sem ela, do grupo
                const Referencia *ref = referencia_de(inst.bed, inst.nome);
                if (ref != NULL)
                    inst.ordem = ref->ordem;
                else
                {
                    int posicao = 99;
                    for (size_t g = 0; g < ORDEM.size(); ++g)
                        if (ORDEM[g] == grupo)
                            posicao = static_cast<int>(g);
                    inst.ordem = 100000 + posicao * 1000 + inst.numero;
                }
                lista.push_back(inst);
            }
        }
    }

    // Ordem de PROCESSAMENTO. Nao tem relacao com a ordem dos .csv de saida,
    // que e sempre a das tabelas de referencia: o csv e remontado inteiro a
    // cada atualizacao e ordenado pelo numero da linha da tabela.
    //
    // O padrao e grupo mais leve primeiro, para as primeiras instancias
    // terminarem em segundos em vez de meio minuto. Com --ordem-csv processa na
    // mesma ordem do csv, fechando um test bed antes de comecar o seguinte.
    if (ORDEM_DO_CSV)
    {
        std::sort(lista.begin(), lista.end(), [](const Instancia &x, const Instancia &y)
                  {
            if (x.bed != y.bed) return x.bed < y.bed;
            if (x.ordem != y.ordem) return x.ordem < y.ordem;
            return x.nome < y.nome; });
    }
    else
    {
        std::sort(lista.begin(), lista.end(), [](const Instancia &x, const Instancia &y)
                  {
            if (x.peso != y.peso) return x.peso < y.peso;
            if (x.bed != y.bed) return x.bed < y.bed;
            if (x.ordem != y.ordem) return x.ordem < y.ordem;
            return x.nome < y.nome; });
    }
    return lista;
}

// ------------------------------------------------------------- saida por bed

static std::string caminho_jsonl(const std::string &bed) { return "resultados_sint_" + bed + ".jsonl"; }
static std::string caminho_csv(const std::string &bed) { return "resultados_sint_" + bed + ".csv"; }

// Extrai o valor de "chave": "valor" de uma linha do .jsonl.
static std::string texto_de(const std::string &linha, const std::string &chave)
{
    const std::string alvo = "\"" + chave + "\": \"";
    size_t inicio = linha.find(alvo);
    if (inicio == std::string::npos)
        return "";
    inicio += alvo.size();
    const size_t fim = linha.find('"', inicio);
    if (fim == std::string::npos)
        return "";
    return linha.substr(inicio, fim - inicio);
}

// Extrai o valor de "chave": numero de uma linha do .jsonl.
static std::string numero_de(const std::string &linha, const std::string &chave)
{
    const std::string alvo = "\"" + chave + "\": ";
    size_t i = linha.find(alvo);
    if (i == std::string::npos)
        return "";
    i += alvo.size();
    size_t j = i;
    while (j < linha.size() && linha[j] != ',' && linha[j] != '}')
        ++j;
    return linha.substr(i, j - i);
}

// Nome da instancia de uma linha do .jsonl, ou "" se a linha estiver incompleta
// (gravacao interrompida no meio). Uma linha incompleta nao conta como feita.
static std::string instancia_de(const std::string &json)
{
    if (json.size() < 2 || json.back() != '}')
        return "";
    if (numero_de(json, "custo_total").empty())
        return "";
    return texto_de(json, "instancia");
}

static const char *CABECALHO_CSV =
    "instancia,test_bed,grupo,ratio,m,n,status,concluiu_em_300s,tempo_construcao_s,"
    "passos,demanda_atendida_fracao,custo_envio,custo_fixo,custo_total,"
    "referencia_bks,coluna_referencia,gap_percent,"
    "instalacoes_abertas,clientes_fracionados,razao_capacidade_demanda\n";

// Monta a linha de csv de um registro do .jsonl, ja com referencia e gap.
// Devolve false se a linha do .jsonl estiver incompleta (gravacao interrompida).
static bool linha_csv(const std::string &json, std::string &saida, int &ordem,
                      bool &dentro_de_300s, bool &excedida)
{
    if (json.size() < 2 || json.back() != '}')
        return false;
    const std::string nome = texto_de(json, "instancia");
    const std::string bed = texto_de(json, "test_bed");
    const std::string status = texto_de(json, "status");
    if (nome.empty() || bed.empty() || status.empty())
        return false;
    const std::string custo = numero_de(json, "custo_total");
    if (custo.empty())
        return false;

    dentro_de_300s = (numero_de(json, "concluiu_em_300s") == "true");
    excedida = (status == "tempo_excedido");

    const Referencia *ref = referencia_de(bed, nome);
    ordem = (ref != NULL) ? ref->ordem : 100000;

    // o gap so faz sentido para solucao completa e com referencia conhecida
    std::string gap;
    if (ref != NULL && ref->tem_valor && status == "concluida")
    {
        const double z = std::strtod(custo.c_str(), nullptr);
        std::ostringstream g;
        g << std::fixed << std::setprecision(4)
          << 100.0 * (z - ref->valor) / ref->valor;
        gap = g.str();
    }

    std::ostringstream l;
    l << nome << ',' << bed << ',' << texto_de(json, "grupo") << ','
      << (ref != NULL ? ref->ratio : std::string("")) << ','
      << numero_de(json, "m") << ',' << numero_de(json, "n") << ','
      << status << ',' << numero_de(json, "concluiu_em_300s") << ','
      << numero_de(json, "tempo_construcao_s") << ',' << numero_de(json, "passos") << ','
      << numero_de(json, "demanda_atendida_fracao") << ','
      << numero_de(json, "custo_envio") << ',' << numero_de(json, "custo_fixo") << ','
      << custo << ','
      << (ref != NULL ? ref->texto : std::string("")) << ','
      << (ref != NULL ? ref->coluna : std::string("")) << ',' << gap << ','
      << numero_de(json, "instalacoes_abertas") << ','
      << numero_de(json, "clientes_fracionados") << ','
      << numero_de(json, "razao_capacidade_demanda") << '\n';
    saida = l.str();
    return true;
}

struct ResumoCsv
{
    size_t registros = 0;
    size_t dentro = 0;
    size_t excedidas = 0;
    size_t com_gap = 0;
    size_t ignoradas = 0;
    bool gravou = false;
    std::string aviso;
};

// Refaz o .csv de um bed a partir do .jsonl dele.
//
// Grava primeiro em resultados_X.csv.tmp e so depois substitui o definitivo,
// de modo que o .csv nunca aparece pela metade. Linhas truncadas do .jsonl sao
// ignoradas em vez de interromper a geracao.
static ResumoCsv gravar_csv_do_bed(const std::string &bed)
{
    ResumoCsv resumo;

    struct Registro
    {
        int ordem = 0;
        std::string linha;
        bool dentro = false;
        bool excedida = false;
    };

    // uma entrada por instancia; se a mesma instancia aparecer duas vezes no
    // .jsonl, vale a ultima
    std::map<std::string, Registro> registros;
    {
        std::ifstream entrada(caminho_jsonl(bed));
        if (!entrada)
        {
            resumo.aviso = caminho_jsonl(bed) + " ainda nao existe";
            return resumo;
        }
        std::string json;
        while (ler_linha(entrada, json))
        {
            if (sem_espacos(json).empty())
                continue;
            Registro reg;
            if (!linha_csv(json, reg.linha, reg.ordem, reg.dentro, reg.excedida))
            {
                ++resumo.ignoradas;
                continue;
            }
            registros[texto_de(json, "instancia")] = reg;
        }
    }

    std::vector<std::pair<int, std::string>> linhas;
    linhas.reserve(registros.size());
    for (std::map<std::string, Registro>::const_iterator it = registros.begin();
         it != registros.end(); ++it)
    {
        ++resumo.registros;
        if (it->second.dentro)
            ++resumo.dentro;
        if (it->second.excedida)
            ++resumo.excedidas;
        linhas.push_back(std::make_pair(it->second.ordem, it->second.linha));
    }
    std::stable_sort(linhas.begin(), linhas.end(),
                     [](const std::pair<int, std::string> &x, const std::pair<int, std::string> &y)
                     { return x.first < y.first; });

    const std::string destino = caminho_csv(bed);
    const std::string temporario = destino + ".tmp";
    {
        std::ofstream saida(temporario);
        if (!saida)
        {
            resumo.aviso = "nao foi possivel criar " + temporario;
            return resumo;
        }
        saida << CABECALHO_CSV;
        for (size_t k = 0; k < linhas.size(); ++k)
            saida << linhas[k].second;
        saida.flush();
        if (!saida)
        {
            resumo.aviso = "falha ao gravar " + temporario + " (disco cheio?)";
            return resumo;
        }
    }

    // rename substitui de uma vez; se o destino estiver preso (aberto no Excel)
    // tenta remover antes, e se ainda falhar avisa sem perder nada
    if (std::rename(temporario.c_str(), destino.c_str()) != 0)
    {
        std::remove(destino.c_str());
        if (std::rename(temporario.c_str(), destino.c_str()) != 0)
        {
            resumo.aviso = "nao foi possivel substituir " + destino +
                           " (feche o arquivo e rode com --csv); os dados estao em " + temporario;
            return resumo;
        }
    }

    resumo.gravou = true;
    // conta quantas linhas sairam com gap preenchido
    for (size_t k = 0; k < linhas.size(); ++k)
    {
        const std::vector<std::string> campos = separar(linhas[k].second, ',');
        if (campos.size() > 16 && !campos[16].empty())
            ++resumo.com_gap;
    }
    return resumo;
}

static void refazer_csvs(bool detalhar)
{
    for (const std::string &bed : BEDS)
    {
        const ResumoCsv resumo = gravar_csv_do_bed(bed);
        if (!resumo.aviso.empty())
            std::cerr << "aviso (bed " << bed << "): " << resumo.aviso << "\n";
        if (!resumo.gravou || !detalhar)
            continue;
        std::cout << caminho_csv(bed) << " : " << resumo.registros << " instancias, "
                  << resumo.dentro << " dentro de 300 s, "
                  << resumo.excedidas << " interrompidas, "
                  << resumo.com_gap << " com gap";
        if (resumo.ignoradas > 0)
            std::cout << ", " << resumo.ignoradas << " linha(s) incompleta(s) ignorada(s)";
        std::cout << "\n";
    }
}

// Se o arquivo terminar sem quebra de linha (execucao interrompida no meio de
// uma gravacao), acrescenta a quebra. Sem isso o proximo registro gravado se
// colaria no pedaco solto e as duas linhas iriam para o lixo.
static void garantir_fim_de_linha(const std::string &caminho)
{
    std::ifstream arquivo(caminho, std::ios::binary | std::ios::ate);
    if (!arquivo)
        return;
    const std::streampos tamanho = arquivo.tellg();
    if (tamanho <= 0)
        return;
    arquivo.seekg(tamanho - std::streamoff(1));
    char ultimo = '\n';
    arquivo.get(ultimo);
    arquivo.close();
    if (ultimo == '\n' || ultimo == '\r')
        return;
    std::ofstream remendo(caminho, std::ios::app);
    if (remendo)
        remendo << "\n";
}

// ----------------------------------------------------------------------- main

int main(int argc, char **argv)
{
    if (argc < 2)
    {
        std::cerr << "uso: " << argv[0] << " <raiz> [limite_s] [threads]\n"
                  << "     " << argv[0] << " <raiz> --csv\n";
        return 1;
    }
    const std::string raiz = argv[1];

    bool somente_csv = false;
    std::vector<std::string> numericos;
    for (int k = 2; k < argc; ++k)
    {
        const std::string arg = argv[k];
        if (arg == "--csv" || arg == "--somente-csv")
            somente_csv = true;
        else if (arg == "--ordem-csv")
            ORDEM_DO_CSV = true;
        else
            numericos.push_back(arg);
    }
    const double limite = (numericos.size() > 0) ? std::atof(numericos[0].c_str())
                                                 : LIMITE_METODOLOGIA;
#ifdef SEM_THREADS
    const unsigned padrao_threads = 1u;
#else
    const unsigned padrao_threads = std::max(1u, std::thread::hardware_concurrency());
#endif
    unsigned threads = (numericos.size() > 1)
                           ? static_cast<unsigned>(std::atoi(numericos[1].c_str()))
                           : padrao_threads;
    if (threads < 1)
        threads = 1;
#ifdef SEM_THREADS
    threads = 1; // compilado sem suporte a std::thread
#endif

    if (!eh_diretorio(raiz))
    {
        std::cerr << "erro: a raiz informada nao existe ou nao e uma pasta:\n"
                  << "       " << raiz << "\n\n"
                  << "a raiz e a pasta que contem Avella/, Guastaroba/ e os tres\n"
                  << "Test Bed*.csv. para encontra-la:\n"
                  << "       find /mnt/d -maxdepth 6 -type d -iname \"Avella\" 2>/dev/null\n";
        return 1;
    }

    // tabelas de referencia: valor de B-KS para o gap e ordem das linhas
    size_t referencias = 0;
    for (const std::string &bed : BEDS)
    {
        const size_t lidas = carregar_referencia_do_bed(raiz, bed);
        referencias += lidas;
        std::cout << "referencia bed " << bed << " : " << lidas << " linhas\n";
    }
    std::cout << "\n";

    if (somente_csv)
    {
        refazer_csvs(true);
        return 0;
    }

    // uma interrupcao pode ter deixado a ultima linha sem quebra
    for (const std::string &bed : BEDS)
        garantir_fim_de_linha(caminho_jsonl(bed));

    // o que ja foi feito, por bed
    std::map<std::string, std::set<std::string>> ja_feitas;
    size_t total_feitas = 0;
    for (const std::string &bed : BEDS)
    {
        std::ifstream anterior(caminho_jsonl(bed));
        std::string linha;
        while (ler_linha(anterior, linha))
        {
            const std::string nome = instancia_de(linha);
            if (!nome.empty() && ja_feitas[bed].insert(nome).second)
                ++total_feitas;
        }
    }

    std::vector<Instancia> todas = listar(raiz);
    std::vector<Instancia> pendentes;
    for (const auto &inst : todas)
        if (!ja_feitas[inst.bed].count(inst.nome))
            pendentes.push_back(inst);

    std::cout << "limite     : " << limite << " s por instancia\n"
              << "threads    : " << threads << "\n"
              << "instancias : " << todas.size() << " encontradas, "
              << total_feitas << " ja feitas, "
              << pendentes.size() << " a processar\n"
              << "referencias: " << referencias << " valores de B-KS carregados\n\n"
              << std::flush;

    // plano de execucao: grupos na ordem em que serao processados, com o peso
    // relativo ao grupo mais leve. Deixa visivel de antemao que um grupo de
    // peso 9 leva perto de nove vezes o tempo do grupo de peso 1.
    if (!pendentes.empty())
    {
        std::vector<std::string> grupos;
        std::map<std::string, size_t> quantos;
        std::map<std::string, double> pesos;
        double menor_peso = 0.0;
        for (size_t k = 0; k < pendentes.size(); ++k)
        {
            const std::string &g = pendentes[k].grupo;
            if (quantos.find(g) == quantos.end())
            {
                grupos.push_back(g);
                pesos[g] = pendentes[k].peso;
                if (menor_peso <= 0.0 || pendentes[k].peso < menor_peso)
                    menor_peso = pendentes[k].peso;
            }
            ++quantos[g];
        }
        std::cout << "ordem de processamento"
                  << (ORDEM_DO_CSV ? " (ordem das tabelas de referencia)"
                                   : " (grupos mais leves primeiro)")
                  << ":\n";
        for (size_t k = 0; k < grupos.size(); ++k)
        {
            const std::string &g = grupos[k];
            std::cout << "  " << std::left << std::setw(14) << g << std::right
                      << std::setw(4) << quantos[g] << " instancias";
            if (menor_peso > 0.0 && pesos[g] > 0.0)
                std::cout << "   peso relativo " << std::fixed << std::setprecision(1)
                          << pesos[g] / menor_peso << "x" << std::defaultfloat;
            std::cout << "\n";
        }
        std::cout << "\nos .csv saem sempre na ordem das tabelas de referencia,\n"
                  << "qualquer que seja a ordem de processamento.\n\n"
                  << std::flush;
    }

    // um .jsonl aberto em modo append por bed
    if (todas.empty())
    {
        std::cerr << "\nerro: nenhuma instancia .plc encontrada sob " << raiz << "\n"
                  << "a estrutura esperada e:\n"
                  << "       <raiz>/Avella/Test bedA/A-1000-1000/p1000-1000-1.plc\n"
                  << "       <raiz>/Avella/Test bedB/...\n"
                  << "       <raiz>/Guastaroba/C-1000-1000/...\n";
        return 1;
    }

    std::map<std::string, std::ofstream> saidas;
    for (const std::string &bed : BEDS)
    {
        saidas[bed].open(caminho_jsonl(bed), std::ios::app);
        if (!saidas[bed])
            std::cerr << "aviso: nao foi possivel abrir " << caminho_jsonl(bed)
                      << " para gravacao\n";
    }

    Trava trava;
    ATOMICO<size_t> proxima(0);
    ATOMICO<size_t> concluidas(0);
    const auto t_inicio = std::chrono::steady_clock::now();

    auto trabalhador = [&]()
    {
        for (;;)
        {
            const size_t k = proxima.fetch_add(1);
            if (k >= pendentes.size())
                return;
            const Instancia &inst = pendentes[k];

            Resultado r;
            Dados d;
            try
            {
                const auto t0 = std::chrono::steady_clock::now();
                d = ler_instancia(inst.arquivo);
                r.tempo_leitura = std::chrono::duration<double>(
                                      std::chrono::steady_clock::now() - t0)
                                      .count();
                construir(d, limite, r);
            }
            catch (const std::exception &e)
            {
                r.status = "erro";
                r.erro = e.what();
                r.concluiu_em_300s = false;
            }

            double soma_d = 0.0, soma_c = 0.0;
            for (double v : d.demandas)
                soma_d += v;
            for (double v : d.capacidades)
                soma_c += v;

            // gap em relacao ao B-KS da tabela de referencia
            const Referencia *ref = referencia_de(inst.bed, inst.nome);
            const bool tem_gap = (ref != nullptr && ref->tem_valor && r.status == "concluida");
            const double gap = tem_gap ? 100.0 * (r.custo_total - ref->valor) / ref->valor : 0.0;

            std::ostringstream js;
            js << std::setprecision(17);
            js << "{\"instancia\": \"" << inst.nome << "\""
               << ", \"test_bed\": \"" << inst.bed << "\""
               << ", \"grupo\": \"" << inst.grupo << "\""
               << ", \"arquivo\": \"" << inst.arquivo << "\""
               << ", \"limite_s\": " << limite
               << ", \"tempo_leitura_s\": " << r.tempo_leitura
               << ", \"m\": " << d.m << ", \"n\": " << d.n
               << ", \"demanda_total\": " << soma_d
               << ", \"capacidade_total\": " << soma_c
               << ", \"razao_capacidade_demanda\": " << (soma_d > 0 ? soma_c / soma_d : 0.0)
               << ", \"status\": \"" << r.status << "\""
               << ", \"concluiu_em_300s\": " << (r.concluiu_em_300s ? "true" : "false")
               << ", \"tempo_construcao_s\": " << r.tempo_construcao
               << ", \"passos\": " << r.passos
               << ", \"demanda_atendida_fracao\": " << r.demanda_atendida_fracao
               << ", \"custo_envio\": " << r.custo_envio
               << ", \"custo_fixo\": " << r.custo_fixo
               << ", \"custo_total\": " << r.custo_total
               << ", \"referencia_bks\": " << (ref != nullptr && ref->tem_valor ? ref->texto : std::string("null"))
               << ", \"gap_percent\": " << (tem_gap ? std::to_string(gap) : std::string("null"))
               << ", \"instalacoes_abertas\": " << r.instalacoes_abertas
               << ", \"clientes_fracionados\": " << r.clientes_fracionados
               << ", \"capacidade_respeitada\": " << (r.capacidade_respeitada ? "true" : "false");
            if (!r.erro.empty())
                js << ", \"erro\": \"" << r.erro << "\"";
            js << "}";

            const size_t feitas = ++concluidas;
            GUARDA(guarda, trava);

            std::ofstream &saida = saidas[inst.bed];
            saida << js.str() << "\n";
            saida.flush();
            if (!saida)
                std::cerr << "aviso: falha ao gravar em " << caminho_jsonl(inst.bed) << "\n";

            std::cout << "[" << feitas << "/" << pendentes.size() << "] "
                      << inst.nome << " (bed " << inst.bed << ") | " << r.status
                      << " | custo " << std::fixed << std::setprecision(2) << r.custo_total;
            if (tem_gap)
                std::cout << " | gap " << std::setprecision(2) << gap << "%";
            else
                std::cout << " | gap -";
            std::cout << " | " << r.instalacoes_abertas << " abertas"
                      << " | " << std::setprecision(1) << 100.0 * r.demanda_atendida_fracao << "% da demanda"
                      << " | " << r.tempo_construcao << "s"
                      << std::defaultfloat << "\n"
                      << std::flush;

            // refaz o csv de vez em quando, para o resultado estar sempre
            // disponivel mesmo se a execucao for interrompida
            if (feitas % INTERVALO_CSV == 0)
            {
                const ResumoCsv resumo = gravar_csv_do_bed(inst.bed);
                if (!resumo.aviso.empty())
                    std::cerr << "aviso (bed " << inst.bed << "): " << resumo.aviso << "\n";
            }
        }
    };

#ifdef SEM_THREADS
    trabalhador();
#else
    std::vector<std::thread> equipe;
    for (unsigned t = 0; t < threads; ++t)
        equipe.push_back(std::thread(trabalhador));
    for (size_t t = 0; t < equipe.size(); ++t)
        equipe[t].join();
#endif
    for (const std::string &bed : BEDS)
        saidas[bed].close();

    const double total_min = std::chrono::duration<double>(
                                 std::chrono::steady_clock::now() - t_inicio)
                                 .count() /
                             60.0;
    std::cout << "\ntempo total: " << std::fixed << std::setprecision(1) << total_min << " min\n"
              << std::defaultfloat << std::string(70, '=') << "\n";
    refazer_csvs(true);
    std::cout << std::string(70, '=') << "\n";
    return 0;
}