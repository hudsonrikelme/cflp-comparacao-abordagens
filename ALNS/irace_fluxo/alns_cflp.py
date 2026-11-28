"""Núcleo do ALNS para o CFLP, compartilhado pelo notebook do experimento e pelo
target-runner do irace. Mantê-lo em um único arquivo garante que a configuração
automática calibre exatamente o mesmo algoritmo que a varredura final executa.

A equivalência com o notebook é verificada por verificar_equivalencia.py.
"""

import inspect
import json
import math
import time
import warnings
from pathlib import Path

import numpy as np
from alns import ALNS
from alns.accept import SimulatedAnnealing
from alns.select import RouletteWheel

try:
    from numba import njit
    TEM_NUMBA = True
except ImportError:
    TEM_NUMBA = False

import ot                      # POT: network simplex do fluxo de custo mínimo

EPS = 1e-9
INVIAVEL = 1e15
TOLERANCIA_S = 0.01
BEDS = ("A", "B", "C")
RAZOES_PUBLICADAS = (1.1, 1.5, 2.0, 3.0, 5.0, 10.0)

# ---------------------------------------------------------------- parâmetros
# Os quatro primeiros são o espaço de configuração explorado pelo irace; os
# demais são fixos, com valor justificado na literatura ou derivado.
PARAMS = {
    "taxa_destruicao": 0.02,
    "decaimento": 0.8,
    "scores": (25.0, 15.0, 8.0, 1.0),
    "temp_final_rel": 1e-3,
    "vies_selecao": 3.0,      # Ropke & Pisinger (2006), p da remoção pelo pior
    "temp_inicial_rel": 0.05,  # Ropke & Pisinger (2006), w
}


# ------------------------------------------------------------------- leitura
def ler_instancia(caminho):
    texto = Path(caminho).read_text()
    v = np.fromstring(texto, dtype=np.float64, sep=" ")
    total = v.size
    if total < 2:
        raise ValueError("arquivo vazio ou truncado")

    a, b = int(v[0]), int(v[1])
    if total == 2 + b + 2 * a + a * b:
        m, n = a, b
    elif total == 2 + a + 2 * b + a * b:
        m, n = b, a
    else:
        raise ValueError("arquivo com %d valores; incompatível com %d x %d" % (total, a, b))

    p = 2
    demandas = v[p:p + n].copy(); p += n
    caps = v[p:p + m].copy(); p += m
    fixos = v[p:p + m].copy(); p += m
    custos = v[p:p + m * n].reshape(m, n)
    return {"m": m, "n": n, "demandas": demandas, "caps": caps, "fixos": fixos,
            "t_custos": np.ascontiguousarray(custos.T),
            "demanda_total": float(demandas.sum()),
            "capacidade_total": float(caps.sum())}


# ----------------------------------------------------------------- avaliação
def _nucleo(abertas, pref, t_custos, demandas, caps, fixos, ordem_cli, eps):
    m, n = caps.shape[0], demandas.shape[0]
    cap = np.zeros(m)
    custo_fixo = 0.0
    for f in range(m):
        if abertas[f]:
            cap[f] = caps[f]
            custo_fixo += fixos[f]
    carga = np.zeros(m)
    envios = np.zeros(n, dtype=np.int64)
    custo_envio = 0.0
    for idx in range(n):
        c = ordem_cli[idx]
        resto = demandas[c]
        for k in range(m):
            if resto <= eps:
                break
            f = pref[c, k]
            livre = cap[f]
            if livre <= eps:
                continue
            envio = resto if resto < livre else livre
            cap[f] = livre - envio
            carga[f] += envio
            custo_envio += t_custos[c, f] * envio
            envios[c] += 1
            resto -= envio
        if resto > eps:
            return custo_fixo, custo_envio, carga, envios, False
    return custo_fixo, custo_envio, carga, envios, True


def _compilar():
    """Compila o núcleo com cache em disco e já o aquece.

    Cada execução do target-runner é um processo novo. Sem o cache, o Numba
    recompilaria esta função a cada vez: medimos 11,4 s de sobrecarga por
    execução, ou 57 min ao longo das 300 execuções da configuração. Com o cache,
    só a primeira paga a compilação.

    O aquecimento acontece aqui, antes de qualquer medição de tempo, para que o
    custo de compilação não entre no orçamento da instância.
    """
    if not TEM_NUMBA:
        return _nucleo
    amostra = (np.ones(2, dtype=bool), np.zeros((2, 2), dtype=np.int32),
               np.ones((2, 2)), np.ones(2), np.ones(2), np.ones(2),
               np.zeros(2, dtype=np.int64), EPS)
    try:
        f = njit(cache=True)(_nucleo)
        f(*amostra)
        return f
    except Exception:   # diretório sem permissão de escrita, por exemplo
        f = njit(_nucleo)
        f(*amostra)
        return f


_NUCLEO = _compilar()

CTX = {}


def preparar_contexto(dados):
    t0 = time.perf_counter()
    t_custos = np.ascontiguousarray(dados["t_custos"], dtype=np.float64)
    razao = dados["fixos"] / (dados["caps"] + 1e-12)
    CTX.clear()
    CTX.update({
        "pref": np.ascontiguousarray(np.argsort(t_custos, axis=1, kind="stable").astype(np.int32)),
        "t_custos": t_custos,
        "demandas": np.ascontiguousarray(dados["demandas"], dtype=np.float64),
        "caps": np.ascontiguousarray(dados["caps"], dtype=np.float64),
        "fixos": np.ascontiguousarray(dados["fixos"], dtype=np.float64),
        "ordem_cli": np.argsort(-dados["demandas"], kind="stable").astype(np.int64),
        "demanda_total": dados["demanda_total"],
        "razao": razao,
        "ordem_razao": np.argsort(razao, kind="stable"),
        "ordem_atrativo": np.argsort(razao + t_custos.mean(axis=0), kind="stable")})
    return time.perf_counter() - t0


def avaliar_guloso(abertas):
    """Construção gulosa do experimento anterior. Referência e plano B."""
    return _NUCLEO(abertas, CTX["pref"], CTX["t_custos"], CTX["demandas"],
                   CTX["caps"], CTX["fixos"], CTX["ordem_cli"], EPS)


_EMD_KW = {"numItermax": 10_000_000}
if "check_marginals" in inspect.signature(ot.emd).parameters:
    _EMD_KW["check_marginals"] = False

FALHAS_REDE = {"n": 0, "motivos": []}


def avaliar_exato(abertas):
    """Fluxo de custo mínimo sobre as instalações abertas (network simplex).

    Destino fictício de custo zero absorve a capacidade excedente, balanceando a
    rede. O plano é conferido antes de ser aceito; se o solver falhar ou devolver
    plano incompleto, a avaliação cai para a gulosa naquela chamada."""
    caps, dem, tc = CTX["caps"], CTX["demandas"], CTX["t_custos"]
    idx = np.flatnonzero(abertas)
    n, k = dem.shape[0], idx.size
    custo_fixo = float(CTX["fixos"][idx].sum())
    carga = np.zeros(caps.shape[0])
    envios = np.zeros(n, dtype=np.int64)
    oferta = np.ascontiguousarray(caps[idx], dtype=np.float64)
    if k == 0 or oferta.sum() < CTX["demanda_total"] - EPS:
        return custo_fixo, 0.0, carga, envios, False

    soma = math.fsum(oferta.tolist())
    destino = np.empty(n + 1, dtype=np.float64)
    destino[:n] = dem
    destino[n] = max(0.0, soma - math.fsum(dem.tolist()))
    M = np.zeros((k, n + 1), dtype=np.float64)
    M[:, :n] = tc[:, idx].T
    M = np.ascontiguousarray(M)

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            G = ot.emd(oferta, destino, M, **_EMD_KW)
        plano = np.ascontiguousarray(G[:, :n])
        escala = max(1.0, float(dem.max()), float(oferta.max()))
        if (float(np.abs(plano.sum(axis=0) - dem).max()) > 1e-6 * escala
                or float((plano.sum(axis=1) - oferta).max()) > 1e-6 * escala):
            raise RuntimeError("plano não respeita oferta/demanda")
    except Exception as e:
        FALHAS_REDE["n"] += 1
        if len(FALHAS_REDE["motivos"]) < 5:
            FALHAS_REDE["motivos"].append("%s: %s" % (type(e).__name__, str(e)[:70]))
        # Não substitui pela avaliação gulosa. Devolver o custo de outro avaliador
        # misturaria dois algoritmos na mesma execução, e o resultado deixaria de
        # ser descritível. O candidato é tratado como inviável, o critério de
        # aceitação o rejeita, e a contagem de falhas vai para a saída.
        return custo_fixo, 0.0, carga, envios, False

    carga[idx] = plano.sum(axis=1)
    envios[:] = (plano > EPS).sum(axis=0)
    return custo_fixo, float((plano * M[:, :n]).sum()), carga, envios, True


def avaliar(abertas):
    return avaliar_exato(abertas)


# ------------------------------------------- teto de iterações por célula
ARQUIVO_CALIBRACAO = Path(__file__).resolve().parent / "calibracao_alns_fluxo.json"
_CALIBRACAO = {"carregada": False, "dados": None}


def carregar_calibracao(caminho=None):
    """Lê calibracao_alns_fluxo.json, produzido pela seção 6 do experimento."""
    if _CALIBRACAO["carregada"]:
        return _CALIBRACAO["dados"]
    p = Path(caminho) if caminho else ARQUIVO_CALIBRACAO
    _CALIBRACAO["dados"] = json.loads(p.read_text()) if p.is_file() else None
    _CALIBRACAO["carregada"] = True
    return _CALIBRACAO["dados"]


def razao_rapida(caminho, m, n):
    with open(caminho, "r") as f:
        v = np.fromstring(f.read(2_000_000), dtype=np.float64, sep=" ")
    if v.size < 2 + n + m:
        v = np.fromstring(Path(caminho).read_text(), dtype=np.float64, sep=" ")
    return float(v[2 + n:2 + n + m].sum() / v[2:2 + n].sum())


def celula_de(caminho, bed):
    """Mesma chave usada pela seção 6 do caderno: bed/grupo/razão."""
    caminho = Path(caminho)
    pasta = caminho.parent.name
    grupo = ("p" + pasta.split("-", 1)[1]) if "-" in pasta else pasta
    try:
        esq, dir_ = grupo[1:].split("-", 1)
        m, n = int(esq), int(dir_)
    except (ValueError, IndexError):
        return "%s/%s/?" % (bed, grupo)
    prox = min(RAZOES_PUBLICADAS, key=lambda x: abs(razao_rapida(caminho, m, n) - x))
    return "%s/%s/%.1f" % (bed, grupo, prox)


def teto_da_instancia(caminho, bed, segundos, limite_referencia=300.0):
    """Teto de iterações da célula, reescalado para o orçamento `segundos`.

    A calibração mede o teto para `limite_referencia` segundos; o irace roda com
    um orçamento menor, e o teto cai na mesma proporção para que o ciclo de
    resfriamento continue completo dentro da janela."""
    cal = carregar_calibracao()
    if cal is None:
        raise RuntimeError("calibracao_alns_fluxo.json não encontrado em %s — "
                           "rode a seção 6 do experimento e copie o arquivo para cá"
                           % ARQUIVO_CALIBRACAO.parent)
    base = cal.get("por_celula", {}).get(celula_de(caminho, bed))
    if base is None:
        base = cal.get("iteracoes_media")
    if not base:
        raise RuntimeError("calibração sem teto para %s" % celula_de(caminho, bed))
    return max(1, int(round(float(base) * segundos / limite_referencia)))


class Estado:
    __slots__ = ("abertas", "_custo", "_carga")

    def __init__(self, abertas):
        self.abertas = abertas
        self._custo = None
        self._carga = None

    def copy(self):
        novo = Estado(self.abertas.copy())
        novo._custo, novo._carga = self._custo, self._carga
        return novo

    def objective(self):
        if self._custo is None:
            custo_fixo, custo_envio, carga, _, viavel = avaliar(self.abertas)
            self._custo = (custo_fixo + custo_envio) if viavel else INVIAVEL
            self._carga = carga
        return self._custo

    def carga(self):
        self.objective()
        return self._carga


# ---------------------------------------------------------------- operadores
def _grau(rng, n_abertas):
    q = int(rng.integers(1, max(2, int(PARAMS["taxa_destruicao"] * n_abertas)) + 1))
    return max(1, min(q, n_abertas - 1))


def _destruir(estado, chaves, rng):
    novo = estado.copy()
    novo._custo = novo._carga = None
    abertas = np.flatnonzero(novo.abertas)
    if abertas.size <= 1:
        return novo
    restantes = list(abertas[np.argsort(chaves, kind="stable")])
    alvos = []
    for _ in range(_grau(rng, abertas.size)):
        i = min(int(len(restantes) * (rng.random() ** PARAMS["vies_selecao"])),
                len(restantes) - 1)
        alvos.append(restantes.pop(i))
    novo.abertas[np.asarray(alvos, dtype=np.int64)] = False
    return novo


def remocao_aleatoria(estado, rng):
    novo = estado.copy()
    novo._custo = novo._carga = None
    abertas = np.flatnonzero(novo.abertas)
    if abertas.size > 1:
        novo.abertas[rng.choice(abertas, size=_grau(rng, abertas.size), replace=False)] = False
    return novo


def remocao_pior_razao(estado, rng):
    return _destruir(estado, -CTX["razao"][estado.abertas], rng)


def remocao_ociosa(estado, rng):
    abertas = estado.abertas
    return _destruir(estado, estado.carga()[abertas] / (CTX["caps"][abertas] + 1e-12), rng)


def remocao_cara(estado, rng):
    return _destruir(estado, -CTX["fixos"][estado.abertas], rng)


def _reabrir(estado, fechadas):
    estado._custo = estado._carga = None
    caps = CTX["caps"]
    falta = CTX["demanda_total"] - float(caps[estado.abertas].sum())
    if falta <= EPS or fechadas.size == 0:
        return estado
    k = int(np.searchsorted(np.cumsum(caps[fechadas]), falta, side="left")) + 1
    estado.abertas[fechadas[:min(k, fechadas.size)]] = True
    return estado


def reparo_razao(estado, rng):
    ordem = CTX["ordem_razao"]
    return _reabrir(estado, ordem[~estado.abertas[ordem]])


def reparo_atrativo(estado, rng):
    ordem = CTX["ordem_atrativo"]
    return _reabrir(estado, ordem[~estado.abertas[ordem]])


def reparo_aleatorio(estado, rng):
    fechadas = np.flatnonzero(~estado.abertas)
    rng.shuffle(fechadas)
    return _reabrir(estado, fechadas)


DESTRUICAO = [remocao_aleatoria, remocao_pior_razao, remocao_ociosa, remocao_cara]
REPARO = [reparo_razao, reparo_atrativo, reparo_aleatorio]


class ParadaHibrida:
    def __init__(self, segundos, iteracoes):
        self.segundos = segundos
        self.iteracoes = iteracoes
        self.feitas = 0
        self._t0 = None

    def __call__(self, rnd, best, current):
        if self._t0 is None:
            self._t0 = time.perf_counter()
        self.feitas += 1
        return (self.feitas > self.iteracoes
                or time.perf_counter() - self._t0 > self.segundos)


def executar(dados, semente, segundos, iteracoes_resfriamento, iteracoes_parada):
    r = {"status": "concluida", "semente": int(semente)}
    preparo = preparar_contexto(dados)
    if dados["capacidade_total"] < dados["demanda_total"] - EPS:
        r["status"] = "instancia_inviavel"
        r["tempo_construcao_s"] = preparo
        return r

    falhas_antes = FALHAS_REDE["n"]
    inicial = Estado(np.ones(dados["m"], dtype=bool))
    t0 = time.perf_counter()
    z0 = inicial.objective()
    if z0 >= INVIAVEL:
        r["status"] = "sem_solucao_viavel"
        r["tempo_construcao_s"] = preparo + time.perf_counter() - t0
        return r

    temp_inicial = -PARAMS["temp_inicial_rel"] * z0 / math.log(0.5)
    temp_final = max(1.0, temp_inicial * PARAMS["temp_final_rel"])
    motor = ALNS(np.random.default_rng(semente))
    for op in DESTRUICAO:
        motor.add_destroy_operator(op)
    for op in REPARO:
        motor.add_repair_operator(op)
    seletor = RouletteWheel(scores=list(PARAMS["scores"]), decay=PARAMS["decaimento"],
                            num_destroy=len(DESTRUICAO), num_repair=len(REPARO))
    aceitacao = SimulatedAnnealing(
        start_temperature=temp_inicial, end_temperature=temp_final,
        step=(temp_final / temp_inicial) ** (1.0 / iteracoes_resfriamento),
        method="exponential")
    parada = ParadaHibrida(max(1.0, segundos - preparo), iteracoes_parada)

    t1 = time.perf_counter()
    resultado = motor.iterate(inicial, seletor, aceitacao, parada)
    busca = time.perf_counter() - t1

    custo_fixo, custo_envio, carga, envios, viavel = avaliar(resultado.best_state.abertas)
    r.update({
        "tempo_construcao_s": preparo + busca,
        "iteracoes": parada.feitas - 1,
        "custo_fixo": float(custo_fixo),
        "custo_envio": float(custo_envio),
        "custo_total": float(custo_fixo + custo_envio),
        "instalacoes_abertas": int(resultado.best_state.abertas.sum()),
        "passos": int(envios.sum()),
        "clientes_fracionados": int((envios > 1).sum()),
        "capacidade_respeitada": bool(np.all(carga <= CTX["caps"] + 1e-6)),
        "demanda_atendida_fracao": float(carga.sum() / CTX["demanda_total"])})
    r["falhas_rede"] = FALHAS_REDE["n"] - falhas_antes
    if not viavel:
        r["status"] = ("falha_na_avaliacao" if r["falhas_rede"]
                       else "sem_solucao_viavel")
    return r


# ------------------------------------------------- referências e instâncias
REFERENCIAS = {}


def carregar_referencias(raiz):
    raiz = Path(raiz)
    REFERENCIAS.clear()
    for bed in BEDS:
        nomes = ["Test Bed%s.csv" % bed, "Test bed%s.csv" % bed, "Test_Bed%s.csv" % bed,
                 "Test_bed%s.csv" % bed, "Test Bed %s.csv" % bed, "TestBed%s.csv" % bed]
        caminho = next((raiz / x for x in nomes if (raiz / x).is_file()), None)
        if caminho is None:
            continue
        linhas = caminho.read_text(errors="replace").splitlines()
        colunas = [c.strip() for c in linhas[0].split(",")]
        col_ref = max((k for k, c in enumerate(colunas) if "B-KS" in c), default=-1)
        col_ratio = next((k for k, c in enumerate(colunas) if "Ratio" in c), -1)
        if col_ref < 0:
            continue
        ordem = 0
        for linha in linhas[1:]:
            campos = [c.strip() for c in linha.split(",")]
            if not campos[0] or "-" not in campos[0] or len(campos) <= col_ref:
                continue
            ordem += 1
            texto = campos[col_ref]
            valor, tem_valor = 0.0, False
            if texto and "*" not in texto:
                try:
                    valor = float(texto)
                    tem_valor = valor > 0.0
                except ValueError:
                    pass
            REFERENCIAS["%s/%s" % (bed, campos[0])] = {
                "valor": valor, "tem_valor": tem_valor,
                "ratio": campos[col_ratio] if 0 <= col_ratio < len(campos) else "",
                "coluna": colunas[col_ref], "ordem": ordem}
    return REFERENCIAS


def referencia_de(bed, nome):
    return REFERENCIAS.get("%s/%s" % (bed, nome))


def bed_do_caminho(caminho):
    partes = [p.lower() for p in Path(caminho).parts]
    if any("test bedb" in p or "test_bedb" in p for p in partes):
        return "B"
    if any("test beda" in p or "test_beda" in p for p in partes):
        return "A"
    if any("guastaroba" in p for p in partes):
        return "C"
    return None


def dimensoes_do_grupo(grupo):
    try:
        esq, dir_ = grupo[1:].split("-", 1)
        return int(esq), int(dir_)
    except (ValueError, IndexError):
        return None, None


def listar_instancias(raiz):
    raiz = Path(raiz)
    pastas = [("A", raiz / "Avella" / "Test bedA"),
              ("B", raiz / "Avella" / "Test bedB"),
              ("C", raiz / "Guastaroba")]
    lista = []
    for bed, pasta in pastas:
        if not pasta.is_dir():
            continue
        for sub in sorted(p for p in pasta.iterdir() if p.is_dir()):
            if "-" not in sub.name:
                continue
            grupo = "p" + sub.name.split("-", 1)[1]
            m, n = dimensoes_do_grupo(grupo)
            for arq in sorted(sub.iterdir()):
                if arq.suffix.lower() != ".plc" or not arq.is_file():
                    continue
                ref = referencia_de(bed, arq.stem)
                lista.append({"nome": arq.stem, "bed": bed, "grupo": grupo,
                              "arquivo": str(arq),
                              "ordem": ref["ordem"] if ref else 100000,
                              "tamanho": (m or 0) * (n or 0)})
    return lista
