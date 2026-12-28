"""O simulador rápido tem de repetir o já conferido, e nenhum sinal pode mudar quando o futuro muda."""
import numpy as np
import pandas as pd

from conftest import fazer_painel
from rompimentos import ect, ect_barras, ect_media, ect_operar, protocolo, sinais, tendencia as te
from rompimentos.carteira import Mercado
from rompimentos.protocolo import Bloco


def _base(seed=1, T=420, N=12, corte=None):
    r = np.random.default_rng(seed)
    c = 20 * np.exp(np.cumsum(r.normal(.003, .03, (T, N)), axis=0))
    if corte:
        c[corte + 1:] *= np.exp(np.cumsum(np.random.default_rng(9).normal(0, .05, (T - corte - 1, N)), axis=0))
    o = c * np.exp(np.random.default_rng(5).normal(0, .01, (T, N)))
    h, l = np.maximum(o, c) * 1.01, np.minimum(o, c) * .99
    v = np.full((T, N), 5e6)
    for x in (o, h, l, c, v):
        x[380:, 3] = np.nan                                         # papel 3 deixa de negociar
    p = fazer_painel(o, h, l, c, v, splits=[(300, 2, 2.0)], prov=[(330, 1, .5, 330, "dinheiro")])
    ind = sinais.calcular(p, protocolo.ler())
    return te.Base(p, ind, Mercado(p, ind, np.zeros(T)), Bloco("t", 210, T - 1))


def test_operacoes_iguais_ao_simulador_conferido(tmp_path, monkeypatch):
    b = _base()
    monkeypatch.setattr(ect_barras, "PASTA", tmp_path)
    pd.DataFrame(dict(d=[0], k=[0], o=[400.0])).to_parquet(tmp_path / "SPY.parquet")
    s = b.sinais(b.romp)
    n = np.full((b.p.T, b.p.N), np.nan)
    es = type("E", (), dict(p=b.p, m=b.m))()
    mesa = ect_operar.Mesa(es, ect.plano("estudo_ect_operar"), dict(base=n, atr=n))
    e, j = s.t.to_numpy() + 1, s.j.to_numpy()
    w = pd.DataFrame(dict(i=0, j=j, t=s.t, e=e, ke=0, pe=b.p.O[e, j], minima_e=b.p.L[e, j]))
    for a, z in ((dict(), dict(stop=.08, media=b.ema)), (dict(prazo=20, media=False, stop=.15), dict(stop=.15, prazo=20))):
        q, y = te.operar(b, s, **a), ect_media.vender(mesa, w, **z)
        assert len(q) > 200 and (q.motivo == y.motivo).all() and np.allclose(q.ret, y.ret) and np.allclose(q.spy, y.spy)
    assert {te.LINHA, te.STOP, te.TERMINAL} <= set(te.operar(b, s).motivo)
    o = te.uma_por_vez(te.operar(b, s))
    assert all((z.e.to_numpy()[1:] > z.x.to_numpy()[:-1]).all() for _, z in o.groupby("j"))


def test_futuro_nao_muda_o_sinal():
    a, b = _base(), _base(corte=350)
    for n in ("romp", "forte", "novo", "dist", "r126"):
        assert np.array_equal(getattr(a, n)[:351], getattr(b, n)[:351], equal_nan=True), n
    assert a.forte.any() and not np.array_equal(a.dist[351:], b.dist[351:], equal_nan=True)


def test_continuidade_e_conta():
    T = 60
    O = np.full((T, 3), 100.0)
    H, L = O + 1, O - 1
    H[5, 0], L[9, 0], L[5, 1], H[5, 1] = 109, 90, 91, 109           # 0 sobe antes; 1 toca os dois no mesmo dia; 2 não toca em nada
    f = lambda e: te._continua(np.full(3, e), np.arange(3), O, H, L, np.full(3, T), .08, 40).tolist()
    assert f(1) == [1, 0, 0] and np.isnan(f(30)).all()
    b = _base()
    o = te.operar(b, b.sinais(b.romp))
    z = o.iloc[[0]]
    c = te.conta(b, z, np.ones(1))
    assert np.isclose(c["final"], 1 + .0625 * z.ret.iloc[0]) and c["compras"] == 1
    m = te.conta(b, o, np.ones(len(o)))
    assert m["investido"] <= 1 and (m["curva"] > 0).all()
