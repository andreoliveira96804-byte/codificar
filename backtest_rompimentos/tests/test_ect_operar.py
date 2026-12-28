"""Testes do backtest com filtros de volume e tendência. Usam só dados sintéticos."""
import dataclasses

import numpy as np
import pandas as pd
import pytest
from conftest import aleatorio, constante, fazer_painel
from test_ect import _estudo

from rompimentos import ect, ect_barras, ect_conta, ect_entradas, ect_operar, eventos, keltner
from rompimentos import ect_operar_analise as oa
from rompimentos.carteira import Parametros, candidatos, simular
from rompimentos.ect_entradas import NB

PL = ect.plano("estudo_ect_operar")
VAZIO = pd.DataFrame(dict(d=np.array([], np.int16), k=np.array([], np.int16), o=np.array([], float)))


# ------------------------------------------------------------------ indicador
def test_contas_do_canal_iguais_as_do_pine():
    x, h, l, c = np.array([10.0, 12, 11, 15]), np.array([11.0, 13, 12, 16]), np.array([9.0, 11, 9, 14]), np.array([10.0, 12, 11, 15])
    assert np.allclose(keltner.ema(x, 3), [10, 11, 11, 13])
    # amplitudes: 2; max(2, |13−10|, |11−10|) = 3; max(3, 0, 3) = 3; max(2, 5, 3) = 5
    assert np.allclose(keltner.atr(h, l, c, 2)[1:], [2.5, 2.75, 3.875]) and np.isnan(keltner.atr(h, l, c, 2)[0])
    assert np.allclose(keltner.maxima_anterior(h, 2)[2:], [13, 13]) and np.isnan(keltner.maxima_anterior(h, 2)[:2]).all()
    assert np.isclose(keltner.volume_relativo(np.array([1.0, 3, 8]), 2)[2], 4)


def test_sinal_exige_maxima_nova_e_fechamento_fora_do_canal():
    n = 60
    h, l, c = np.full(n, 101.0), np.full(n, 99.0), np.full(n, 100.0)
    h[40], c[40] = 110, 100.5                                       # furou a máxima, mas fechou dentro do canal
    h[50], c[50] = 109, 109                                         # fechou fora do canal, mas a máxima de 110 ainda está nos 20 candles anteriores
    assert not keltner.rompimento(h, l, c)["sinal"].any()
    h[40], c[40] = 101, 100
    r = keltner.rompimento(h, l, c)
    assert np.flatnonzero(r["sinal"]).tolist() == [50]
    base = 100 + 2 / 21 * 9
    assert np.isclose(r["base"][50], base) and np.isclose(r["atr"][50], (2 * 19 + 10) / 20) and np.isclose(r["cima"][50], base + 2 * 2.4)


def test_candles_contados_da_abertura_e_sem_misturar_dias():
    d, k = np.array([0, 0, 0, 0, 1, 1]), np.array([0, 5, 13, 77, 0, 1])
    o, v = np.arange(1.0, 7), np.full(6, 10.0)
    D, A, Z, O, H, L, C, V = keltner.agrupar(d, k, o, o + .5, o - .5, o + .1, v, 12)
    assert D.tolist() == [0, 0, 0, 1] and A.tolist() == [0, 2, 3, 4] and Z.tolist() == [1, 2, 3, 5]
    assert O.tolist() == [1, 3, 4, 5] and H.tolist() == [2.5, 3.5, 4.5, 6.5] and L.tolist() == [.5, 2.5, 3.5, 4.5] and np.allclose(C, [2.1, 3.1, 4.1, 6.1]) and V.tolist() == [20, 10, 10, 20]


def test_volume_contra_a_mesma_hora_dos_dias_anteriores():
    d, k = np.repeat(np.arange(4), 2), np.tile([0, 10], 4)
    linha, r = ect_entradas.volume_por_hora(d, k, np.array([1.0, 3, 2, 2, 3, 1, 6, 6]), 3)
    assert np.isnan(r[:3]).all() and np.isclose(r[3, 0], 6 / 2) and np.isclose(r[3, 5], 3) and np.isclose(r[3, 10], 12 / 4) and np.isclose(r[3, 77], 3)


# ------------------------------------------------------------------ candles de 5 minutos fabricados a partir do painel
def _barras(p, j, g, semente=0, todas=False):
    """Um passeio dentro de cada pregão que respeita abertura, máxima, mínima e fechamento diários."""
    r, partes = np.random.default_rng(semente + j), []
    dias = range(p.T) if todas else range(max(0, g - 25), min(p.T, g + 61))
    for t in dias:
        if np.isnan(p.C[t, j]):
            continue
        w = np.interp(np.arange(NB + 1), [0, NB], [p.O[t, j], p.C[t, j]]) * (1 + np.r_[0, r.normal(0, .004, NB - 1), 0])
        w = np.clip(w, p.L[t, j], p.H[t, j])
        o, c = w[:-1], w[1:]
        h, l = np.maximum(o, c), np.minimum(o, c)
        h[r.integers(NB)], l[r.integers(NB)] = p.H[t, j], p.L[t, j]
        v = r.exponential(1, NB) * p.V[t, j] / NB
        partes.append(pd.DataFrame(dict(d=t, k=np.arange(NB), o=o, h=h, l=l, c=c, v=v)))
    return pd.concat(partes, ignore_index=True).astype(dict(d=np.int16, k=np.int16))


@pytest.fixture(scope="module")
def mercado(tmp_path_factory):
    """Painel aleatório com splits, proventos, suspensão e deslistagem, e os candles de 5 minutos correspondentes."""
    p = aleatorio(T=420, N=40, semente=5)
    p = dataclasses.replace(p, datas=np.array([str(x.date()) for x in pd.bdate_range("2023-10-02", periods=p.T)]))
    r = np.random.default_rng(3).normal(.0004, .01, p.T)
    p.spy["C"] = 400 * np.exp(np.cumsum(r))
    p.spy["O"] = p.spy.C.shift().fillna(400.0) * 1.001
    pasta = tmp_path_factory.mktemp("barras5")
    for j in range(p.N):
        _barras(p, j, 290).to_parquet(pasta / f"T{j}.parquet")
    spy = pd.DataFrame(dict(d=np.repeat(np.arange(p.T), NB), k=np.tile(np.arange(NB), p.T)))
    o, c = p.spy.O.to_numpy()[spy.d], p.spy.C.to_numpy()[spy.d]
    spy.assign(o=o + (c - o) * spy.k / NB).astype(dict(d=np.int16, k=np.int16)).to_parquet(pasta / "SPY.parquet")
    return p, pasta


def _montar(p, pasta, mp):
    mp.setattr(ect_barras, "PASTA", pasta)
    es = _estudo(p, np.full(p.N, 290), np.arange(p.N))
    es.ev["tk"], es.ev["nota"] = [f"T{j}" for j in range(p.N)], np.where(np.arange(p.N) % 5 == 0, .3, np.where(np.arange(p.N) % 5 == 1, .5, .6))
    es.ev["gap_d"] = p.datas[es.ev.g]
    return es


@pytest.fixture(scope="module")
def preparado(mercado):
    p, pasta = mercado
    with pytest.MonkeyPatch.context() as mp:
        es = _montar(p, pasta, mp)
        yield es, *ect_operar.preparar(es)


# ------------------------------------------------------------------ entradas
def test_compra_no_candle_seguinte_e_dentro_da_janela(preparado):
    es, mesa, d, ent, s = preparado
    assert len(s) > 500 and set(s["min"]) == {5, 15, 30, 60} and (s.t > 290).all() and (s.t <= 350).all()
    for m in (60, 15):
        z = s[(s.tipo == "keltner") & (s["min"] == m)]
        n = m // 5
        cheio = z.k == NB - 1
        assert ((z.k + 1) % n == 0)[~cheio].all() and (z.ke[~cheio] == z.k[~cheio] + 1).all() and (z.e[~cheio] == z.t[~cheio]).all()
        assert (z.ke[cheio] == 0).all() and (z.e[cheio] == z.t[cheio] + 1).all()
    b = pd.concat([pd.read_parquet(ect_barras.PASTA / f"T{j}.parquet").assign(j=j) for j in range(es.p.N)]).set_index(["j", "d", "k"]).o
    q = s[s.ke > 0]
    assert np.allclose(q.pe, b.loc[list(zip(q.j, q.e, q.ke))]) and np.allclose(s.pe[s.ke == 0], es.p.O[s.e[s.ke == 0], s.j[s.ke == 0]])
    assert (ent["keltner 60 min + filtros"].filtros).all() and (ent["sem esperar o fechamento"].hora >= 2).all()


def test_sinal_intradiario_refeito_em_pandas(preparado):
    """Outro caminho para o mesmo sinal: reamostra, EMA e ATR com pandas."""
    es, mesa, d, ent, s = preparado
    for j in (0, 1, 7):                                             # 0 tem desdobramento
        b = pd.read_parquet(ect_barras.PASTA / f"T{j}.parquet")
        m = es.p.M[b.d, j]
        b = b.assign(**{c: b[c] * m for c in "ohlc"}, g=b.k // 6)
        c = b.groupby(["d", "g"]).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"), v=("v", "sum")).reset_index()
        ema = c.c.ewm(span=20, adjust=False).mean()
        tr = pd.concat([c.h - c.l, (c.h - c.c.shift()).abs(), (c.l - c.c.shift()).abs()], axis=1).max(axis=1)
        atr = pd.Series(np.r_[np.full(19, np.nan), tr[:20].mean(), tr[20:]]).ewm(alpha=1 / 20, adjust=False).mean()
        sinal = (c.h > c.h.rolling(20).max().shift()) & (c.c > ema + 2 * atr) & c.d.between(291, 350)
        z = s[(s.tipo == "keltner") & (s["min"] == 30) & (s.j == j)]
        e = c[sinal & (c.index < len(c) - 1)]
        assert len(z) > 0 and list(zip(e.d, e.g)) == list(zip(z.t, z.k // 6))
        vol = c.v / c.v.rolling(20).mean().shift()
        assert np.allclose(z.vol, vol[e.index])


def test_futuro_trocado_nao_muda_sinal(mercado, preparado, monkeypatch, tmp_path):
    p, _ = mercado
    es, mesa, d, ent, s = preparado
    corte, r = 320, np.random.default_rng(1)
    q = dataclasses.replace(p, **{k: getattr(p, k).copy() for k in ("O", "H", "L", "C", "V")})
    f = r.uniform(.5, 2, (p.T - corte - 1, p.N))
    for k in ("O", "H", "L", "C"):
        getattr(q, k)[corte + 1:] *= f
    q.V[corte + 1:] *= r.uniform(.5, 2, f.shape)
    for j in range(p.N):
        b = pd.read_parquet(ect_barras.PASTA / f"T{j}.parquet")
        k = (b.d > corte).to_numpy()
        for c in "ohlc":
            b.loc[k, c] *= f[b.d[k] - corte - 1, j]
        b.loc[k, "v"] *= r.uniform(.5, 2, k.sum())
        b.to_parquet(tmp_path / f"T{j}.parquet")
    pd.read_parquet(ect_barras.PASTA / "SPY.parquet").to_parquet(tmp_path / "SPY.parquet")
    fs = _montar(q, tmp_path, monkeypatch)
    _, d2, _, s2 = ect_operar.preparar(fs)
    pd.testing.assert_frame_equal(d[d.t <= corte].reset_index(drop=True), d2[d2.t <= corte].reset_index(drop=True))
    col = ["tipo", "min", "i", "t", "k", "fecho", "vol", "hora", "tend", "filtros", "filtros_hora", "e", "ke"]
    a, b = (z[z.t < corte][col].reset_index(drop=True) for z in (s, s2))
    pd.testing.assert_frame_equal(a, b)


def test_variantes_diarias_em_caso_montado():
    o, h, l, c, v = constante(T=330, N=1)
    o[250:, 0], h[250:, 0], l[250:, 0], c[250:, 0], v[250, 0] = 108, 110, 106, 108, 1e7
    h[255, 0], c[255, 0], v[255, 0] = 114, 113, 3e6                 # volume 3 vezes a mediana, mas só 2,07 vezes a média, que inclui o dia do gap
    es = _estudo(fazer_painel(o, h, l, c, v), [250], [0])
    es.ev["nota"] = .6
    d, kd = ect_entradas.dias(es, PL)
    z = d[d.t == 255].iloc[0]
    assert np.isclose(z.vol, 3e6 / ((19 * 1e6 + 1e7) / 20)) and np.isclose(z.vol_mediana, 3)
    for r in ("rompimento", "regra pedida", "volume 1,5x", "volume pela mediana", "fechamento forte", "até 20 pregões", "segurou o gap", "topo do gap", "keltner diário"):
        assert z[r], r
    assert np.isclose(z.resistencia, 110) and not d[(d.t != 255)]["regra pedida"].any() and (z["sem esticar"] == (3 <= es.ind.ATR[254, 0]))
    v[255, 0] = 2.5e6                                               # abaixo de 2 vezes a média e acima de 2 vezes a mediana
    es = _estudo(fazer_painel(o, h, l, c, v), [250], [0])
    es.ev["nota"] = .6
    z = ect_entradas.dias(es, PL)[0].query("t == 255").iloc[0]
    assert not z["regra pedida"] and z["volume pela mediana"] and z["volume 1,5x"]


# ------------------------------------------------------------------ vendas
def _mesa(p, es, tmp_path, monkeypatch, **kd):
    monkeypatch.setattr(ect_barras, "PASTA", tmp_path)
    VAZIO.to_parquet(tmp_path / "SPY.parquet")
    n = np.full((p.T, p.N), np.nan)
    return ect_operar.Mesa(es, PL, {**dict(base=n, atr=n), **kd})


def test_vendas_em_caso_montado(tmp_path, monkeypatch):
    o, h, l, c, v = constante(T=330, N=1, o=100.0, h=101.0, l=99.0, c=100.0)
    atr = np.full((330, 1), 2.0)
    p = fazer_painel(o, h, l, c, v)
    es = _estudo(p, [250], [0])
    s = pd.DataFrame(dict(i=[0], j=[0], t=[259], k=[NB], e=[260], ke=[0], pe=[100.0], minima_e=[99.0]))
    base = np.full((330, 1), 90.0)
    mesa = _mesa(p, es, tmp_path, monkeypatch, atr=atr, base=base)
    um = lambda x, s=s: mesa.operar(s, x).iloc[0]
    assert um("10 pregões").x == 270 and um("20 pregões").x == 280 and um("linha do meio").x == 320 and np.isclose(um("10 pregões").ret, .999 / 1.001 - 1)
    # stop em 96: tocado durante o dia, e depois aberto abaixo
    l[265, 0] = 95
    z = um("stop de 2 ATR")
    assert (z.x, z.px, z.motivo) == (265, 96, ect_operar.STOP) and np.isclose(z.pregoes, 5.5)
    o[264, 0], l[264, 0] = 93, 92
    z = um("stop de 2 ATR")
    assert (z.x, z.px, z.motivo) == (264, 93, ect_operar.STOP_ABERTURA)
    z = mesa.operar(s.assign(minima_e=95.5), "stop de 2 ATR").iloc[0]
    assert (z.x, z.px) == (260, 96)                                 # stop no próprio dia da compra
    # trilha: o maior fechamento − 6 sobe de 94 para 104 quando fecha a 110; o fechamento seguinte a 103 vende na abertura de depois
    c[262, 0], c[263, 0], o[264, 0] = 110, 103, 102.5
    z = um("trilha de 3 ATR")
    assert (z.x, z.px, z.motivo) == (264, 102.5, ect_operar.LINHA)
    base[262:, 0] = 104
    z = um("linha do meio")
    assert (z.x, z.px) == (264, 102.5)
    # prazo além dos dados: fora do resultado, em aberto na conta
    tarde = s.assign(t=324, e=325)
    assert len(mesa.operar(tarde, "10 pregões")) == 0 and mesa.operar(tarde, "10 pregões", abertas=True).x.tolist() == [330]


def test_mesmo_resultado_do_estudo_de_eventos(preparado):
    """Compra na abertura e venda por prazo têm de dar o mesmo retorno, líquido e contra o SPY, do código já auditado."""
    es, mesa, d, ent, s = preparado
    q = ent["rompimento"]
    a = mesa.operar(q, "10 pregões")
    b = eventos.avaliar(es.m, q[["j", "t"]].reset_index(drop=True), es.bl, [10, 20], mesa.c)
    b = b[b.ret_10.notna()].reset_index(drop=True)
    assert len(a) == len(b) > 100 and np.allclose(a.ret, b.ret_10) and np.allclose(a.exc, b.exc_10)
    for x in range(341, 350):                                       # papel 8 deixa de negociar em 350: último fechamento, contra o SPY da abertura seguinte
        q8 = ect_operar.diaria(es, pd.DataFrame(dict(i=[8], j=[8], t=[x - 1])))
        z, w = mesa.operar(q8, "10 pregões").iloc[0], eventos.avaliar(es.m, q8[["j", "t"]], es.bl, [10], mesa.c).iloc[0]
        assert (z.x, z.motivo) == (350, ect_operar.TERMINAL) and np.isclose(z.ret, w.ret_10) and np.isclose(z.exc, w.exc_10)
    a, b = mesa.operar(q, "20 pregões"), eventos.avaliar(es.m, q[["j", "t"]].reset_index(drop=True), es.bl, [20], mesa.c).dropna(subset="ret_20")
    assert np.allclose(a.exc, b.exc_20)


def test_venda_no_mesmo_dia_e_spy_na_mesma_hora(preparado):
    es, mesa, d, ent, s = preparado
    q = ent["keltner 30 min"]
    o = mesa.operar(q[(q.ke > 0) & (q.e == q.t)].drop_duplicates(["i", "t"]), "mesmo dia")
    p, z = es.p, o.iloc[5]
    ini = p.spy.O[z.e] + (p.spy.C[z.e] - p.spy.O[z.e]) * z.ke / NB
    assert (o.x == o.e).all() and not o.duplicated(["i", "t"]).any() and np.isclose(z.ret, .999 * p.C[z.e, z.j] / (1.001 * z.pe) - 1) and np.isclose(z.exc, z.ret - (p.spy.C[z.e] / ini - 1))
    assert o.pregoes.between(0, 1).all()


def test_linha_do_meio_no_grafico_do_sinal(preparado):
    es, mesa, d, ent, s = preparado
    o = mesa.operar(ent["keltner 60 min"], "linha do meio")
    assert ((o.x > o.e) | ((o.x == o.e) & (o.kx > o.ke))).all() and (o.x <= o.e + 60).all() and (o.pregoes > 0).all()
    k = o.motivo == ect_operar.LINHA
    assert k.mean() > .5 and np.allclose(o.px[k & (o.kx == 0)], es.p.O[o.x[k & (o.kx == 0)], o.j[k & (o.kx == 0)]])


# ------------------------------------------------------------------ conta
@pytest.mark.parametrize("rf", [0.0, .0002])
def test_conta_igual_a_carteira_do_protocolo(cfg, rf):
    """Com sinal no fechamento e venda por prazo, a conta nova tem de repetir a carteira do protocolo centavo a centavo."""
    from rompimentos import sinais
    from rompimentos.carteira import Mercado
    from rompimentos.protocolo import Bloco
    p, b = aleatorio(N=45), Bloco("t", 210, 419)
    ind = sinais.calcular(p, cfg)
    s = sinais.tabela(p, ind, cfg, b)[0].query("regra == 'A'")
    m = Mercado(p, ind, np.full(p.T, rf))
    a = simular(m, candidatos(s), b, Parametros.do_protocolo(cfg))
    e, j = s.t.to_numpy() + 1, s.j.to_numpy()
    ok = e < p.T
    e, j, s = e[ok], j[ok], s[ok]
    x, kx, px, mot = ect_operar._sair(0, 10, 0.0, e, j, p.O[e, j], p.L[e, j], p.O, p.L, p.C, m.C_marca, p.M, p.C, p.C, m.ultima, True)
    o = pd.DataFrame(dict(i=0, j=j, t=s.t, k=NB, e=e, ke=0, pe=p.O[e, j], x=x, kx=kx, px=px, motivo=mot, adv20=s.adv20))
    n = ect_conta.conta(m, o, b, Parametros.do_protocolo(cfg))
    assert len(a.operacoes) > 60 and len(n.operacoes) == len(a.operacoes)
    for c in ("patrimonio", "caixa", "a_receber", "acoes", "n_posicoes", "custos", "proventos", "compras", "vendas", "juros"):
        assert np.allclose(a.diario[c], n.diario[c], atol=1e-6), c
    assert np.allclose(np.sort(a.operacoes.ret_liquido), np.sort(n.operacoes.ret_liquido))


def test_conta_durante_o_pregao(preparado, cfg):
    es, mesa, d, ent, s = preparado
    o = ect_conta.ordens_da_conta(mesa, ent["keltner 15 min"], "mesmo dia", .5)
    par = Parametros.do_protocolo(cfg)
    r = ect_conta.conta(es.m, o, es.bl, par)
    f, d_ = r.operacoes, r.diario
    assert len(f) > 50 and (f.e == f.k_saida).all() and (d_.n_posicoes == 0).all() and f.groupby("e").size().max() <= 10 and (d_.caixa > 0).all()
    assert np.isclose(d_.patrimonio.iloc[-1] - par.capital, f.resultado.sum() + d_.juros.sum())
    teto = d_.set_index("k").patrimonio.shift()[f.e].to_numpy() * .1
    assert (f.valor_entrada * 1.001 <= teto + 1e-6).all()
    # no mesmo dia, a vaga é de quem dá sinal antes
    dia = f.groupby("e").size().idxmax()
    cand = o[o.t == dia].sort_values(["k", "adv20"], ascending=[True, False])
    assert set(f[f.e == dia].j) == set(cand.j.head(10))
    # venda dez pregões depois: patrimônio fecha com a soma das operações
    r = ect_conta.conta(es.m, ect_conta.ordens_da_conta(mesa, ent["keltner 15 min"], "10 pregões", .5), es.bl, par)
    assert (r.diario.n_posicoes <= 10).all() and r.diario.n_posicoes.max() == 10 and np.isclose(r.diario.patrimonio.iloc[-1] - par.capital, r.operacoes.resultado.sum() + r.diario.juros.sum())
    assert not any(((a.e < b.k_saida) & (b.e < a.k_saida)) for _, g in r.operacoes.groupby("j") for a, b in zip(g.iloc[:-1].itertuples(), g.iloc[1:].itertuples()))


# ------------------------------------------------------------------ análise
def test_uma_posicao_por_vez():
    o = pd.DataFrame(dict(i=[0, 0, 0, 0, 1], e=[5, 7, 15, 16, 6], ke=[0, 0, 0, 0, 0], x=[15, 17, 25, 26, 16], kx=[0, 0, 0, 0, 0]))
    assert oa.sem_sobrepor(o).e.tolist() == [5, 15, 6]


def test_criterio_de_leitura():
    base = dict(n=100, ic_inf=0, ic_sup=0, erro_padrao=1, cedo=1, recente=1, com_25pb=1)
    r = oa.Resultados.julgar([dict(base, valor=1, p=.001), dict(base, valor=1, p=.001, com_25pb=-1), dict(base, valor=1, p=.04), dict(base, valor=1, p=.001, cedo=-1), dict(base, valor=1, p=.3), dict(n=10, valor=np.nan, p=np.nan)])
    assert r.leitura.tolist() == ["evidência robusta", "indício", "indício", "inconclusivo", "inconclusivo", "amostra insuficiente"] and np.isclose(r.p_holm[0], .005)


def test_analise_completa_em_dados_sinteticos(preparado, monkeypatch):
    es, mesa, d, ent, s = preparado
    es = dataclasses.replace(es, pl={**es.pl, "inferencia": dict(bloco=10, bloco_horizontes_longos=20, reamostragens=200, semente=1, ic=.95)})
    mesa = ect_operar.Mesa(es, {**PL, "testes": {**PL["testes"], "minimo": 3}}, mesa.kd)
    saida = {}
    for m in (oa, ect_conta):
        monkeypatch.setattr(m, "csv", lambda t, nome: saida.setdefault(nome, t))
    o = ect_operar.grade(mesa, ent)
    assert not o[o.saida != "mesmo dia"].duplicated(["entrada", "saida", "i"]).any()
    r = oa.Resultados(mesa, d, ent, o)
    for f in (r.regra, r.indicador, r.variantes, r.saidas, r.grade, r.escolha, r.notas, r.mesma_hora, r.posteriores):
        f()
    assert set(r.a.nota) == {.5, .6}
    k = saida["operar_regra"].query("periodo == '2023 a 2026'").set_index("entrada").operacoes
    assert k["rompimento"] >= k["rompimento + volume"] >= k["regra pedida"] and k["comprar logo"] == 32
    g = saida["operar_grade"]
    assert g.t_est.is_monotonic_decreasing and (g.p_entre_todas >= g.p_sozinha - 1e-12).all() and (g.p_entre_todas.diff().dropna() >= 0).all()
    t = r.contra_spy(r.g[("rompimento", "10 pregões")], "10 pregões")
    assert np.isclose(g.set_index(["entrada", "saida"]).acima_spy[("rompimento", "10 pregões")], t["valor"])
    # diferença entre dois grupos iguais é zero, e a mesma conta da média sai pelos dois caminhos
    z = r.g[("rompimento", "10 pregões")]
    assert np.isclose(r.menos(z, z, "10 pregões")["valor"], 0) and np.allclose(r.sorteio(r.s, z.t.to_numpy(), z.exc.to_numpy()).std(ddof=1), t["erro_padrao"])
    y = saida["operar_trajetoria"].query("pregao == 20").set_index("entrada").acima_spy
    assert np.isclose(y["rompimento"], g.set_index(["entrada", "saida"]).acima_spy[("rompimento", "20 pregões")])
    q = saida["operar_regra_checagens"].set_index("checagem").acima_spy
    assert q["custo de 0,00% por lado"] > q["a regra pedida"] > q["custo de 0,50% por lado"]


def test_faixa_de_abertura(tmp_path, monkeypatch):
    from rompimentos import ect_faixa as ef
    o, h, l, c, v = constante(T=330, N=1, o=100.0, h=101.0, l=99.0, c=100.0)
    p = fazer_painel(o, h, l, c, v)
    es = _estudo(p, [250], [0])
    mesa = _mesa(p, es, tmp_path, monkeypatch)
    s = pd.DataFrame(dict(i=[0], j=[0], t=[259], e=[260]))
    def barras(resto):                                              # três barras formam a faixa 99,5 a 100,5
        x = [(100, 100.5, 99.8), (100, 100.2, 99.5), (100, 100.3, 99.9), *resto]
        pd.DataFrame([dict(d=260, k=k, o=a, h=b, l=m, c=a, v=1.0) for k, (a, b, m) in enumerate(x)]).to_parquet(tmp_path / "X.parquet")
        return ef.comprar(s, np.array(["X"]), 3)
    assert np.isnan(barras([(100, 100.5, 99.0)]).pe[0])             # encostar não é romper
    z = barras([(100, 100.4, 99.0), (100.2, 100.9, 100.1), (100.6, 100.8, 100.0)])
    assert (z.ke[0], z.pe[0], z.topo[0], z.piso[0], z.minima_e[0]) == (4, 100.5, 100.5, 99.5, 100.0)     # a mínima antes da compra não conta
    assert barras([(100.8, 100.9, 100.7)]).pe[0] == 100.8           # abriu acima da faixa: paga a abertura
    vende = lambda q, **k: ef.com_stop(mesa, mesa.operar(q, "20 pregões"), q.piso.to_numpy(), **k).iloc[0]
    l[261:, 0] = 99.6
    assert vende(z).x == 280 and vende(z).motivo == ect_operar.PRAZO
    l[265, 0] = 99.4
    r = vende(z)
    assert (r.x, r.px, r.motivo) == (265, 99.5, ect_operar.STOP) and vende(z, so_no_dia=True).x == 280
    o[264, 0], l[264, 0] = 98, 97
    r = vende(z)
    assert (r.x, r.px, r.motivo) == (264, 98, ect_operar.STOP_ABERTURA)
    r = vende(barras([(100.2, 100.9, 99.5)]))
    assert (r.x, r.px) == (260, 99.5) and np.isclose(r.ret, 99.5 / 100.5 * .999 / 1.001 - 1)


def test_venda_pela_media(preparado, tmp_path, monkeypatch):
    from rompimentos import ect_faixa, ect_media as em
    es, mesa, d, ent, s = preparado
    q = ent["rompimento"].drop_duplicates("i")
    a = mesa.operar(q, "20 pregões")
    b = em.vender(mesa, a[["i", "j", "t", "e", "ke", "pe", "minima_e"]], prazo=20)
    assert len(a) > 20 and np.allclose(a.ret, b.ret) and np.allclose(a.exc, b.exc)
    a, b = ect_faixa.com_stop(mesa, a, (a.pe * .95).to_numpy()), em.vender(mesa, a[["i", "j", "t", "e", "ke", "pe", "minima_e"]], stop=.05, prazo=20)
    assert np.allclose(a.ret, b.ret) and a.motivo.isin([ect_operar.STOP, ect_operar.STOP_ABERTURA]).any()
    o, h, l, c, v = constante(T=330, N=1, o=100.0, h=101.0, l=99.0, c=100.0)
    c[262, 0] = 95
    p = fazer_painel(o, h, l, c, v)
    mesa = _mesa(p, _estudo(p, [250], [0]), tmp_path, monkeypatch)
    s = pd.DataFrame(dict(i=[0], j=[0], t=[259], k=[NB], e=[260], ke=[0], pe=[100.0], minima_e=[99.0]))
    m = np.full((330, 1), 99.0)
    um = lambda **k: em.vender(mesa, s, media=m, **k).iloc[0]
    assert (um().x, um().px, um().motivo) == (263, 100, ect_operar.LINHA)       # fecha abaixo em 262, vende na abertura de 263
    assert (um(minimo=20).x, um(minimo=20).motivo) == (329, em.ABERTA)          # antes do mínimo a média não vale; fim dos dados: último fechamento
