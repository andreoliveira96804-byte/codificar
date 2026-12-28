"""Testes do estudo do que acontece depois do gap. Usam só dados sintéticos."""
import dataclasses

import numpy as np
import pandas as pd
from conftest import aleatorio, constante, fazer_painel
from test_ect import _estudo

from rompimentos import ect_depois as dp


def test_janela_comeca_depois_do_gap_e_para_antes_do_proximo_evento():
    assert dp.fim_da_janela(np.array([10, 40, 10, 95]), np.array([0, 0, 1, 1]), 100, 60).tolist() == [39, 99, 70, 99]


def test_so_o_primeiro_rompimento_conta_para_quem_ainda_nao_rompeu():
    i, A = np.array([0, 0, 0, 0, 1, 1, 1]), np.array([0, 1, 0, 1, np.nan, 0, 1])
    assert dp.sem_rompimento_antes(i, A).tolist() == [True, True, False, False, True, True, True]


def test_padroes_sao_exclusivos():
    r = dp.padrao(np.array([3, 6, np.inf, np.inf, 5]), np.array([np.inf, 2, 4, np.inf, 1]))
    assert r.tolist() == ["rompeu logo", "rompeu depois", "devolveu o gap", "nem um nem outro", "rompeu logo"]


def _gaps():
    """Papel 0: rompe no dia do gap e de novo cinco pregões depois. Papel 1: rompe por pouco e volta para testar o nível."""
    o, h, l, c, v = constante(T=330, N=2)
    for x, y in ((o, 108), (h, 110), (l, 106), (c, 108)):
        x[251:, 0] = y
    o[250, 0], h[250, 0], l[250, 0], c[250, 0] = 109, 112, 107, 110
    h[255, 0], c[255, 0] = 114, 113
    o[250:, 1], h[250:, 1], l[250:, 1], c[250:, 1] = 101.5, 103, 101.2, 102
    l[252, 1], c[252, 1] = 100.1, 101
    return fazer_painel(o, h, l, c, v)


def test_dia_do_gap_nao_conta_e_a_resistencia_passa_a_ser_a_maxima_do_gap():
    es = _estudo(_gaps(), [250, 270, 250], [0, 0, 1])
    es.ev["nota"] = [.6, .2, .1]
    d = dp.dias(es, 60)
    z = d[d.i == 0]
    assert es.ev.A[0] == 1 and z.idade.min() == 1 and z.t.max() == 269          # a janela para antes do segundo evento
    r = z[z.A == 1]
    assert r.idade.tolist() == [5] and np.isclose(r.resistencia.iloc[0], 112)
    assert z.em_risco.sum() == 5 and z[z.em_risco].idade.max() == 5 and z[z.acima_da_maxima].idade.tolist() == [5] and not z.abaixo_do_gap.any()
    e = d[(d.i == 2) & (d.E == 1)]
    assert e.idade.tolist()[0] == 2                                            # reteste do nível rompido no dia do gap


def test_rompimento_anterior_a_liberacao_da_nota_nao_conta():
    es = _estudo(_gaps(), [250], [0])
    es.ev["nota"], es.ev["e1"] = .6, 257                           # nota liberada depois do rompimento do quinto pregão
    d = dp.dias(es, 60)
    assert d.idade.min() == 6 and not (d.A == 1).any() and d.em_risco.all()


def test_janela_nao_olha_o_futuro():
    p, ate = aleatorio(), 320
    j = np.arange(p.N)
    es = _estudo(p, np.full(p.N, 300), j)
    es.ev["nota"] = .5
    q = dataclasses.replace(p, **{k: getattr(p, k).copy() for k in ("O", "H", "L", "C", "V")})
    for k in ("O", "H", "L", "C", "V"):
        getattr(q, k)[ate + 1:] *= np.random.default_rng(1).uniform(.5, 2, (p.T - ate - 1, p.N))
    fs = _estudo(q, np.full(p.N, 300), j)
    fs.ev["nota"] = .5
    a, b = (d[d.t <= ate].reset_index(drop=True) for d in (dp.dias(es, 60), dp.dias(fs, 60)))
    pd.testing.assert_frame_equal(a, b)


def test_analise_completa_em_dados_sinteticos(monkeypatch):
    """Percorre todas as tabelas com retornos inventados e confere as identidades entre elas."""
    p = aleatorio(T=420, N=90, semente=11)
    p = dataclasses.replace(p, datas=np.array([str(x.date()) for x in pd.bdate_range("2023-12-01", periods=p.T)]))
    rng = np.random.default_rng(2)
    g, j = (z.ravel() for z in np.meshgrid(np.arange(215, 350, 65), np.arange(p.N), indexing="ij"))
    es = _estudo(p, g, j)
    n = len(es.ev)
    es.ev["nota"] = rng.integers(-2, 16, n) / 20
    es.ev["faixa"] = np.select([es.ev.nota <= .1, es.ev.nota < .5], ["baixa", "média"], "alta")
    es.ev["gap"], es.ev["ret20_antes"], es.ev["tk"] = rng.uniform(.08, .4, n), rng.normal(0, .1, n), "T"
    es.ev["gap_d"] = p.datas[es.ev.g]
    es.ev["trimestre"] = pd.PeriodIndex(es.ev.gap_d, freq="Q").astype(str)
    saida = {}
    monkeypatch.setattr(dp, "csv", lambda d, nome: saida.setdefault(nome, d))
    monkeypatch.setattr(dp.ect, "plano", lambda nome="estudo_ect", _p=dp.ect.plano: {**_p(nome), "inferencia": dict(bloco=20, bloco_horizontes_longos=30, reamostragens=50, semente=1, ic=.95)} if nome == "estudo_ect" else _p(nome))
    es = dataclasses.replace(es, pl=dp.ect.plano())
    a = dp.Depois(es)
    for f in (a.testes, a.comportamento, a.frequencia, a.por_regra, a.romper_ou_nao, a.espera, a.tipo_por_faixa, a.checagens_depois):
        f()
    pri = a.p[a.p.regra == "A"]
    assert (a.p.idade >= 1).all() and not pri.i.duplicated().any()
    t = saida["depois_testes_principais"].set_index("teste")
    assert t.n_1["D2"] == pri.exc_10.notna().sum()                             # quem rompe em D2 é exatamente o primeiro rompimento de cada evento
    assert np.allclose(saida["depois_padroes"].groupby("faixa").parcela.sum(), 1)
    k = saida["depois_tipo_por_faixa"].query("faixa == 'todas'").set_index(["comparacao", "tipo"])
    u = saida["depois_testes_tipos"].set_index("teste")
    assert k.casos_1[("aprovado − reprovado", "B")] == u.n_1["B"] and k.casos_0[("esperar o reteste − comprar logo", "E")] == u.n_0["E"]
    c, f = saida["depois_curva"], saida["depois_frequencia"].query("regra == 'A' and ate == 60").set_index("faixa")
    assert np.allclose(c[c.pregao == 60].set_index("faixa").ja_rompeu, f.valor.loc[["baixa", "média", "alta"]]) and (c.groupby("faixa").ja_rompeu.diff().dropna() >= 0).all()
    e = saida["depois_esperar"]
    assert np.allclose(e.esperar - e.comprar_logo, e.diferenca) and (e.parcela_que_comprou.between(0, 1)).all()
    # trechos encadeados dão o acumulado sem custo
    r = saida["depois_retorno"].query("periodo == '2023 a 2026' and faixa == 'todas'")
    assert set(r.tipo) == {"acumulado", "trecho"} and len(r) == 10
    # a regressão só com a nota é a inclinação dentro do trimestre
    a.com_controles()
    w = a.x[(a.x.janela >= 20) & a.x.ate_A.notna()].assign(y=lambda z: (z.ate_A <= 20).astype(float))
    n_, y_ = (w[c] - w.groupby("q")[c].transform("mean") for c in ("nota", "y"))
    rf = saida["depois_com_controles"].query("variavel == 'nota'").set_index(["medida", "modelo"])
    assert np.isclose(rf.valor[("rompeu em até 20 pregões", "só a nota")], .5 * (n_ * y_).sum() / (n_ ** 2).sum()) and len(rf) == 6
    # o recorte sem outro evento usa a janela de cada evento, e "todos" repete a tabela principal
    a.x.loc[a.x.index % 4 == 0, "janela"] = 30
    a.sem_outro_evento()
    z, s = a.x[a.x.f_exc_60.notna()], saida["depois_sem_outro_evento"].set_index(["ate", "recorte"])
    d60 = saida["depois_retorno_alta_baixa"].query("periodo == '2023 a 2026' and tipo == 'acumulado' and ate == 60").iloc[0]
    assert s.diferenca[(60, "todos")] == d60.diferenca and s.eventos[(20, "todos")] == s.eventos[(20, "sem outro evento no prazo")]
    assert s.eventos[(60, "sem outro evento no prazo")] == (z.janela >= 60).sum() < len(z)
