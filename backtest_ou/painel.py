"""Transforma os arquivos baixados em matrizes [dia x ação], sem olhar para o futuro."""
import json
import zipfile
from bisect import bisect_left
from pathlib import Path

import numpy as np

CORTE_CAP = 1e-4          # slide 16: valor de mercado do mês anterior > 0,01% do mercado total

# Cisões (spin-offs) que a API não registra. Sem isto, a queda do preço no dia da cisão viraria
# prejuízo falso e sinal falso de compra. Detalhes no próprio arquivo.
ARQ_CISOES = Path(__file__).parent / "cisoes.json"


def _grupos(listas, continuo):
    """Liga o mesmo papel ao longo dos meses, mesmo se mudou de ticker (FB -> META) ou se a empresa foi
    reorganizada (BLK, XOM). continuo(m, ticker) diz se o preço do ticker não deu salto entre os meses m-1 e m."""
    pai = {}

    def acha(x):
        while pai[x] != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    def une(a, b):
        pai[acha(a)] = acha(b)

    por_figi, antes, cik_antes = {}, {}, {}
    for m, L in enumerate(listas):
        agora, cik = {}, {}
        for x in L:
            agora.setdefault(x["ticker"], x)
        for t, x in agora.items():
            k = (m, t)
            pai[k] = k
            if x["cik"]:
                cik.setdefault(x["cik"], []).append(t)
            f = x["share_class_figi"]
            if f:
                if f in por_figi:
                    une(k, por_figi[f])
                por_figi[f] = k
        com_passado = {acha((m - 1, t)) for t in antes}
        com_futuro = {acha((m, t)) for t in agora}
        for t, x in agora.items():
            y = antes.get(t)
            if y and acha((m, t)) not in com_passado and acha((m - 1, t)) not in com_futuro:
                if (x["cik"] and x["cik"] == y["cik"]) or x["name"] == y["name"] or continuo(m, t):
                    une((m, t), (m - 1, t))
        for c, ts in cik.items():     # empresa que tinha um só ticker e trocou por outro (RE -> EG)
            velho = cik_antes.get(c, [])
            if (len(ts) == len(velho) == 1 and ts != velho and velho[0] not in agora and ts[0] not in antes
                    and acha((m, ts[0])) not in com_passado and acha((m - 1, velho[0])) not in com_futuro):
                une((m, ts[0]), (m - 1, velho[0]))
        antes, cik_antes = agora, cik
    return {k: acha(k) for k in pai}


def monta(raiz, avisos=False):
    raiz = Path(raiz)
    dias = sorted(p.stem for p in (raiz / "grouped").glob("????-??-??.npz"))
    fim_mes = sorted({d[:7]: d for d in dias}.values())
    listas = [json.loads((raiz / "listas" / f"{d}.json").read_text()) for d in fim_mes]
    det = {p.stem: json.loads(p.read_text()) for p in sorted((raiz / "detalhes").glob("????-??-??.json"))}
    mes_i = {d[:7]: i for i, d in enumerate(fim_mes)}
    mes_do_dia = np.array([mes_i[d[:7]] for d in dias])
    bruto = []                       # um dicionário de vetores por pregão, ordenado por ticker
    for d in dias:
        z = np.load(raiz / "grouped" / f"{d}.npz")
        o = np.argsort(z["t"])
        bruto.append({k: z[k][o] for k in ("t", "o", "c", "v")})

    def procura(i, cand):
        """Posição de cada ticker de cand no pregão i e se ele foi negociado."""
        t = bruto[i]["t"]
        k = np.minimum(np.searchsorted(t, cand), len(t) - 1)
        return k, (t[k] == cand) & (cand != "")

    def continuo(m, t):
        i0, i1 = dias.index(fim_mes[m - 1]), dias.index(fim_mes[m])
        c = []
        for i in range(i0, i1 + 1):
            k, ok = procura(i, np.array([t]))
            if not ok[0]:
                return False
            c.append(bruto[i]["c"][k[0]])
        return np.abs(np.diff(np.log(c))).max() < 0.12

    grupo = _grupos(listas, continuo)

    liquidos = {grupo[(mes_i[d[:7]], t)] for d, v in det.items() for t in v if (mes_i[d[:7]], t) in grupo}
    ids = sorted(liquidos)
    col = {g: j for j, g in enumerate(ids)}
    M, N, T = len(fim_mes), len(ids), len(dias)
    tick = np.full((M, N), "", dtype="U12")
    nome = np.full(N, "", dtype="U60")
    for (m, t), g in grupo.items():
        if g in col:
            tick[m, col[g]] = t if tick[m, col[g]] == "" else min(tick[m, col[g]], t, key=len)
    for m, L in enumerate(listas):
        for x in L:
            j = col.get(grupo[(m, x["ticker"])])
            if j is not None:
                nome[j] = (x["name"] or "")[:60]

    log = []
    # Em mês de troca de ticker usa o novo assim que ele negocia. Exceção: se o código novo já era de outra
    # empresa no mês anterior, espera o antigo sumir.
    C, O, V = (np.full((T, N), np.nan) for _ in range(3))
    tk_dia = np.full((T, N), "", dtype="U12")
    for m in range(M):
        novo, velho = tick[m], tick[max(m - 1, 0)]
        de_outro = np.isin(novo, velho[velho != ""]) & (novo != velho)
        for i in np.flatnonzero(mes_do_dia == m):
            kn, on = procura(i, novo)
            kv, ov = procura(i, velho)
            usa_velho = ov & (~on | de_outro)
            k, ok = np.where(usa_velho, kv, kn), on | ov
            for M_, campo in ((C, "c"), (O, "o"), (V, "v")):
                M_[i, ok] = bruto[i][campo][k[ok]]
            tk_dia[i, ok] = np.where(usa_velho, velho, novo)[ok]

    # Código que troca de dono no meio do mês (BAM, BHVN, DOC): cada empresa fica só com os seus dias.
    def apaga(i, j):
        C[i, j] = O[i, j] = V[i, j] = np.nan
        tk_dia[i, j] = ""

    for m in range(1, M):
        novo, velho = tick[m], tick[m - 1]
        perdeu = {velho[j]: j for j in np.flatnonzero((velho != "") & (velho != novo))}
        dm = np.flatnonzero(mes_do_dia == m)
        for j1 in np.flatnonzero((novo != "") & (velho != novo)):
            j0, t = perdeu.get(novo[j1]), novo[j1]
            if j0 is None:
                continue
            if velho[j1] == "" and novo[j0] == "":      # sem aviso na lista: a troca é o maior salto de preço
                salto = [abs(np.log(C[i, j0] / C[i - 1, j0])) if tk_dia[i, j0] == t else -1 for i in dm]
                troca = dm[int(np.nanargmax(salto))]
                log.append(("código trocou de dono", dias[troca], t, nome[j0], nome[j1]))
                for i in dm:
                    apaga(i, j1 if i < troca else j0) if i != troca else None
            elif velho[j1] == "":                       # o dono antigo ganhou código novo
                for i in dm:
                    if tk_dia[i, j0] == t:
                        apaga(i, j1)
            else:                                       # o dono novo já existia com outro código
                usa = [i for i in dm if tk_dia[i, j1] == t]
                for i in dm:
                    if usa and i >= usa[0] and tk_dia[i, j0] == t:
                        apaga(i, j0)

    # eventos: s = ações novas por ação antiga; dv = dividendo em US$ por ação
    S, DV = np.ones((T, N)), np.zeros((T, N))
    linha = {d: i for i, d in enumerate(dias)}
    por_dia = {}

    def coluna(i, t):
        if i not in por_dia:
            por_dia[i] = {}
            for j in np.flatnonzero(tk_dia[i] != ""):   # em caso de disputa, vale quem já negociava na véspera
                if tk_dia[i, j] not in por_dia[i] or (i and np.isfinite(C[i - 1, j])):
                    por_dia[i][tk_dia[i, j]] = j
        return por_dia[i].get(t)

    def acha_dia(d):
        i = bisect_left(dias, d)
        return i if i < T else None

    ajuste_real = np.ones((T, N))    # só desdobramentos de verdade (cisão não multiplica as ações)
    vistos = set()
    cis = json.loads(ARQ_CISOES.read_text()) if ARQ_CISOES.exists() else {}
    for x in json.loads((raiz / "splits.json").read_text()):
        i = acha_dia(x["execution_date"])
        j = coluna(i, x["ticker"]) if i is not None else None
        if j is None or i == 0 or (i, j) in vistos:
            continue
        vistos.add((i, j))
        s = x["split_to"] / x["split_from"]
        q = C[i, j] / C[i - 1, j]
        if np.isfinite(q) and abs(np.log(q * s)) > 0.35 and abs(np.log(q)) < 0.5 * abs(np.log(s)):
            log.append(("desdobramento ignorado (preço não confirma)", dias[i], x["ticker"], s, round(q, 3)))
            continue
        S[i, j] *= s
        if x["split_from"] < 100:
            ajuste_real[i, j] *= s
    cambio = {"USD": 1.0, "CAD": 0.73, "EUR": 1.08, "GBP": 1.27}
    vd = set()
    for x in json.loads((raiz / "dividends.json").read_text()):
        i = acha_dia(x["ex_dividend_date"])
        j = coluna(i, x["ticker"]) if i is not None else None
        ch = (i, j, x["cash_amount"], x["dividend_type"])
        if j is None or i == 0 or ch in vd or x["currency"] not in cambio:
            continue
        vd.add(ch)
        q = x["cash_amount"] * cambio[x["currency"]]
        if q > 0.5 * C[i - 1, j]:
            log.append(("dividendo ignorado (> 50% do preço)", dias[i], x["ticker"], q, C[i - 1, j]))
            continue
        DV[i, j] += q
    for x in cis.get("cisoes", []):
        i = linha[x["data"]]
        j = coluna(i, x["ticker"])
        if j is None:
            log.append(("cisão sem a empresa-mãe no painel", x["data"], x["ticker"], 0, 0))
            continue
        if "nova" in x:
            k, ok = procura(i, np.array([x["nova"]]))
            DV[i, j] += x["razao"] * bruto[i]["c"][k[0]] if ok[0] else np.nan
        DV[i, j] += x.get("dinheiro", 0.0)
        S[i, j] *= x.get("fator", 1.0)
        ajuste_real[i, j] *= x.get("fator", 1.0)

    # último fechamento válido -> retorno total; ausência = NaN
    R, Roo = np.full((T, N), np.nan), np.full((T, N), np.nan)
    ult, fator, div = C[0].copy(), np.ones(N), np.zeros(N)
    for i in range(1, T):
        fator, div = fator * S[i], div * S[i] + DV[i]
        ok = np.isfinite(C[i])
        R[i, ok] = (C[i, ok] * fator[ok] + div[ok]) / ult[ok] - 1
        ult[ok], fator[ok], div[ok] = C[i, ok], 1.0, 0.0
        if i + 1 < T:   # da abertura do dia i à abertura do dia i+1
            Roo[i] = (O[i + 1] * S[i + 1] + DV[i + 1]) / O[i] - 1

    # Para apurar o resultado: quem estava posicionado num dia sem negociação só sai na reabertura, então
    # o salto da reabertura entra no dia parado. Falência com ação suspensa = perda de 100%.
    Rpos = R.copy()
    for j in range(N):
        v = np.flatnonzero(np.isfinite(C[:, j]))
        if len(v) and v[-1] - v[0] + 1 > len(v):
            for i in np.setdiff1d(np.arange(v[0], v[-1]), v)[::-1]:
                Rpos[i, j], Rpos[i + 1, j] = Rpos[i + 1, j], 0.0
    for t, d in cis.get("suspensas_ate_zero", []):
        i = linha[d]
        Rpos[i + 1, coluna(i, t)] = -1.0

    # valor de mercado no fim de cada mês = preço x nº de ações (último trimestre conhecido)
    cap = np.full((M, N), np.nan)
    acoes, desde, duvida = np.full(N, np.nan), 0, np.zeros(N, bool)
    acum = np.cumprod(ajuste_real, axis=0)
    fm = [linha[d] for d in fim_mes]
    for m, d in enumerate(fim_mes):
        if d in det:
            novo = np.full(N, np.nan)
            for t, v in det[d].items():
                j = col.get(grupo.get((m, t)))
                if j is not None and tick[m, j] == t:
                    novo[j] = v["share_class_shares_outstanding"] or v["weighted_shares_outstanding"] or np.nan
            velho = acoes * acum[fm[m]] / acum[desde]
            # Queda > 40% no nº de ações em um trimestre é quase sempre erro da API (ela demora a refletir
            # desdobramentos): mantém o valor antigo, a menos que a queda se repita no trimestre seguinte.
            suspeito = (novo < 0.6 * velho) & ~duvida
            acoes = np.where(np.isfinite(novo) & ~suspeito, novo, velho)
            duvida, desde = suspeito, fm[m]
        cap[m] = acoes * acum[fm[m]] / acum[desde] * C[fm[m]]
        cap[m, tick[m] == ""] = np.nan
    return dict(dias=np.array(dias), fim_mes=np.array(fim_mes), mes_do_dia=mes_do_dia, tick=tick, tk_dia=tk_dia,
                nome=nome, R=R, Rpos=Rpos, Roo=Roo, C=C, O=O, V=V, S=S, DV=DV, cap=cap, log=log)


def universo(P, corte=CORTE_CAP, top=None):
    """universo[m] = ações negociáveis durante o mês m (decidido com o valor de mercado do mês m-1)."""
    cap = P["cap"]
    U = np.zeros(cap.shape, bool)
    for m in range(1, len(cap)):
        c = np.nan_to_num(cap[m - 1])
        U[m] = c >= np.sort(c)[-top] if top else c > corte * c.sum()
    return U


def juros_diarios(arq_zip, dias):
    """Taxa livre de risco diária (Kenneth French). Após o último dado publicado, repete o valor final."""
    with zipfile.ZipFile(arq_zip) as z:
        txt = z.read(z.namelist()[0]).decode("latin1").splitlines()
    rf = {l[:8]: float(l.split(",")[-1]) / 100 for l in txt if l[:8].isdigit()}
    ult, out = 0.0, []
    for d in dias:
        ult = rf.get(d.replace("-", ""), ult)
        out.append(ult)
    return np.array(out)
