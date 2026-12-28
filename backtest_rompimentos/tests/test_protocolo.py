"""Exemplos determinísticos exigidos pelo protocolo antes do teste final."""
import numpy as np
import pytest

from conftest import aleatorio, constante, fazer_painel, rodar
from rompimentos import sinais
from rompimentos.protocolo import Bloco

T0 = 230


def com_rompimento(fech=101.0, maxima=105.0, prox_abertura=104.0, volume=1e6, T=260):
    O, H, L, C, V = constante(T)
    O[T0], H[T0], L[T0], C[T0], V[T0] = 99, maxima, 98, fech, volume
    O[T0 + 1:], H[T0 + 1:], L[T0 + 1:], C[T0 + 1:] = prox_abertura, prox_abertura + 1, prox_abertura - 1, prox_abertura
    return fazer_painel(O, H, L, C, V)


def test_a_sinaliza_e_entra_na_abertura_seguinte(cfg):
    r, s, _ = rodar(com_rompimento(), cfg)
    a = s[(s.regra == "A") & (s.t == T0)]
    assert len(a) == 1 and a.resistencia.iloc[0] == 100
    op = r.operacoes.iloc[0]
    assert (op.t, op.e, op.preco_entrada) == (T0, T0 + 1, 104.0)      # não captura a alta de 100 a 104
    assert op.k_saida == op.e + 10 and op.motivo == "prazo"


@pytest.mark.parametrize("fech", [100.0, 99.5])
def test_a_toque_ou_fechamento_igual_nao_sinaliza(cfg, fech):
    _, s, _ = rodar(com_rompimento(fech=fech), cfg)
    assert not ((s.regra == "A") & (s.t == T0)).any()


@pytest.mark.parametrize("volume,passa", [(2_000_000, True), (1_999_999, False)])
def test_b_volume_exato_e_dia_atual_fora_da_media(cfg, volume, passa):
    _, s, _ = rodar(com_rompimento(volume=volume), cfg)
    b = s[(s.regra == "B") & (s.t == T0)]
    assert (len(b) == 1) == passa
    if passa:
        assert b.rvol.iloc[0] == 2.0


def test_c_exige_as_duas_medias(cfg):
    O, H, L, C, V = constante()
    O[:60], H[:60], L[:60], C[:60] = 300, 301, 299, 300               # passado caro: SMA200 acima do preço
    O[T0], H[T0], L[T0], C[T0] = 99, 105, 98, 101
    _, s, _ = rodar(fazer_painel(O, H, L, C, V), cfg)
    assert ((s.regra == "A") & (s.t == T0)).any() and not ((s.regra == "C") & (s.t == T0)).any()
    _, s2, _ = rodar(com_rompimento(), cfg)
    assert ((s2.regra == "C") & (s2.t == T0)).any()


def test_d_referencia_2_exige_atr_ate_1_60(cfg):
    d, tol = cfg["sinais"]["D"], float(cfg["sinais"]["tolerancia_relativa"])
    assert sinais.passa_contracao(1.60, 2.0, d["fator"], tol) and not sinais.passa_contracao(1.601, 2.0, d["fator"], tol)


def test_d_janelas_do_atr(cfg):
    """Barra do rompimento fora da medida: ATR de t-1 contra a média de [t-21, t-2]."""
    O, H, L, C, V = constante()
    for i in range(T0 - 16, T0):                                      # faixa encolhe de 4 para 0,4
        O[i], H[i], L[i], C[i] = 98, 98.2, 97.8, 98
    H[T0 - 17], O[T0], H[T0], L[T0], C[T0] = 100, 99, 120, 80, 101    # barra do rompimento enorme
    p = fazer_painel(O, H, L, C, V)
    ind = sinais.calcular(p, cfg)
    atr = ind.ATR[:, 0]
    assert np.isclose(ind.ATR_ref[T0, 0], atr[T0 - 21:T0 - 1].mean())
    assert atr[T0 - 1] < 0.8 * ind.ATR_ref[T0, 0] < atr[T0]
    assert ind.D[T0, 0]


@pytest.mark.parametrize("minima,fech,esperado", [(100, 102, "comprado"), (99, 100, "comprado"), (101, 103, "comprado"),
                                                  (98, 102, "cancelado_minima"), (99.5, 99.9, "cancelado_fechamento"), (101.5, 103, "expirado")])
def test_e_reteste(cfg, minima, fech, esperado):
    O, H, L, C, V = constante()
    O[T0], H[T0], L[T0], C[T0] = 99, 105, 98, 104
    O[T0 + 1:], H[T0 + 1:], L[T0 + 1:], C[T0 + 1:] = 104, 106, 103, 105       # longe da faixa
    O[T0 + 3], H[T0 + 3], L[T0 + 3], C[T0 + 3] = 103, 104, minima, fech
    r, s, ret = rodar(fazer_painel(O, H, L, C, V), cfg, "E")
    x = ret[ret.t == T0].iloc[0]
    assert (x.R, x.a) == (100, 4) and x.resultado == esperado          # faixa de 99 a 101
    if esperado == "comprado":
        assert x.u == T0 + 3 and r.operacoes.iloc[0].e == T0 + 4
    else:
        assert not ((r.operacoes.e > T0) & (r.operacoes.e <= T0 + 6)).any() if len(r.operacoes) else True
    # rompimentos novos durante a pendência são ignorados
    assert not ((ret.t > T0) & (ret.t <= x.u)).any()


def test_f_faixa_e_eficiencia(cfg):
    f, tol = cfg["sinais"]["F"], float(cfg["sinais"]["tolerancia_relativa"])
    ok = lambda a, e: sinais.passa_consolidacao(a, e, f["amplitude_maxima"], f["eficiencia_maxima"], tol)
    assert ok(0.08, 0.30) and not ok(0.081, 0.1) and not ok(0.05, 0.31)
    ind = sinais.calcular(com_rompimento(), cfg)                       # fechamentos todos iguais: eficiência zero
    assert ind.EFI[T0, 0] == 0 and np.isclose(ind.AMP[T0, 0], 100 / 96 - 1) and ind.F[T0, 0]
    O, H, L, C, V = constante(o=100, h=100.1, l=99.9, c=100)
    for n, i in enumerate(range(T0 - 16, T0 + 1)):                     # subida contínua e estreita não é lateralização
        O[i], H[i], L[i], C[i] = 100 + .1 * n, 100.2 + .1 * n, 99.9 + .1 * n, 100.1 + .1 * n
    C[T0], H[T0] = 103, 103.5
    ind = sinais.calcular(fazer_painel(O, H, L, C, V), cfg)
    assert ind.A[T0, 0] and ind.AMP[T0, 0] < 0.08 and ind.EFI[T0, 0] > 0.99 and not ind.F[T0, 0]


@pytest.mark.parametrize("dia", [T0 - 5, T0, T0 + 1, T0 + 4])
def test_split_2_por_1_e_neutro(cfg, dia):
    base = com_rompimento(volume=2.5e6)
    r0, s0, _ = rodar(base, cfg)
    X = [x.copy() for x in (base.O, base.H, base.L, base.C)]
    for x in X:
        x[dia:] /= 2
    V = base.V.copy()
    V[dia:] *= 2
    r1, s1, _ = rodar(fazer_painel(*X, V, splits=[(dia, 0, 2.0)]), cfg)
    assert np.allclose(r0.diario.patrimonio, r1.diario.patrimonio)
    assert s0.regra.tolist() == s1.regra.tolist() and np.allclose(s0.rvol, s1.rvol)
    assert np.allclose(r0.operacoes.ret_liquido, r1.operacoes.ret_liquido)


@pytest.mark.parametrize("abertura,minima,preco,motivo", [(90, 89, 90, "stop_na_abertura"), (97, 94, 95, "stop"), (97, 95, 95, "stop"), (97, 95.5, None, None)])
def test_stop_em_95(cfg, abertura, minima, preco, motivo):
    """Entrada a 103 com ATR 4: stop em 95. Abertura a 90 sai a 90 (antes dos custos); toque sai a 95."""
    O, H, L, C, V = constante()
    O[T0 - 5], H[T0 - 5], L[T0 - 5], C[T0 - 5] = 97, 98, 94, 98       # TR = 4 e mínima de 10 dias abaixo do stop
    O[T0], H[T0], L[T0], C[T0] = 98.5, 101.5, 97.5, 101              # TR = 4
    O[T0 + 1:], H[T0 + 1:], L[T0 + 1:], C[T0 + 1:] = 103, 104, 100, 103
    O[T0 + 2], H[T0 + 2], L[T0 + 2], C[T0 + 2] = abertura, 98, minima, 97
    r, _, _ = rodar(fazer_painel(O, H, L, C, V), cfg, stop=True)
    op = r.operacoes.iloc[0]
    assert (op.preco_entrada, op.stop_inicial) == (103, 95)
    if preco is None:
        assert op.k_saida > T0 + 2
    else:
        assert (op.motivo, op.preco_saida, op.k_saida) == (motivo, preco, T0 + 2)
        assert np.isclose(op.resultado, op.qtd_entrada * (preco - 103) - op.custos)


def test_stop_sobe_com_as_minimas_de_10_dias_concluidos(cfg):
    O, H, L, C, V = constante(T=290)
    O[T0], H[T0], L[T0], C[T0] = 98.5, 101.5, 97.5, 101
    for n, i in enumerate(range(T0 + 1, 290)):                        # sobe 1 por dia
        O[i], H[i], L[i], C[i] = 102 + n, 103 + n, 101 + n, 102.5 + n
    q = T0 + 15                                                       # queda: abre em 111, toca a mínima de 10 dias
    m10 = L[q - 10:q, 0].min()
    O[q], H[q], L[q], C[q] = m10 + 0.5, m10 + 40, m10 - 3, m10 + 1    # máxima absurda do próprio dia não pode elevar o stop
    r, _, _ = rodar(fazer_painel(O, H, L, C, V), cfg, stop=True)
    op = r.operacoes.iloc[0]
    assert op.motivo == "stop" and op.k_saida == q and np.isclose(op.preco_saida, m10)


def test_futuro_nao_altera_passado(cfg):
    p = aleatorio()
    corte = 320
    q = aleatorio()
    g = np.random.default_rng(1)
    f = np.exp(g.normal(0, 0.3, (p.T - corte - 1, p.N)))
    for a in (q.O, q.H, q.L, q.C):
        a[corte + 1:] *= f
    q.V[corte + 1:] *= g.uniform(0.2, 5, q.V[corte + 1:].shape)
    q.M[corte + 1:] *= 3
    b = Bloco("x", 200, p.T - 1)
    for regra in "ABCDEF":
        for kw in ({}, dict(stop=True), dict(risco=0.01)):
            (r1, s1, _), (r2, s2, _) = rodar(p, cfg, regra, 1e-4, b, **kw), rodar(q, cfg, regra, 1e-4, b, **kw)
            ig = lambda x, y, c: x[x[c] <= corte].reset_index(drop=True).equals(y[y[c] <= corte].reset_index(drop=True))
            col = ["regra", "j", "t", "R", "rvol", "atr_t", "adv20"]
            assert ig(s1[col], s2[col], "t")
            d = ["k", "patrimonio", "caixa", "acoes", "n_posicoes"]
            assert ig(r1.diario[d], r2.diario[d], "k")
            if len(r1.ordens):
                o = ["k", "j", "ordem_no_ranking", "limite", "reserva"]
                assert ig(r1.ordens[o], r2.ordens[o], "k")


@pytest.mark.parametrize("kw", [{}, dict(custo=0.005), dict(stop=True), dict(risco=0.015), dict(remunera_caixa=False)])
def test_reconciliacao_do_patrimonio(cfg, kw):
    p = aleatorio()
    for regra in "ACE":
        r, _, _ = rodar(p, cfg, regra, 2e-4, **kw)
        d, o = r.diario, r.operacoes
        assert len(o) > 5
        # dia a dia: preço das posições + proventos + juros − custos
        preco = d.acoes.diff() - d.compras + d.vendas
        assert np.allclose(d.patrimonio.diff()[1:], (preco + d.proventos + d.juros - d.custos)[1:], atol=1e-6)
        # total: soma das operações + juros
        assert np.isclose(d.patrimonio.iloc[-1] - 1e5, o.resultado.sum() + d.juros.sum(), atol=1e-6)
        assert np.isclose(o.custos.sum(), d.custos.sum()) and (d.caixa > -1e-6).all() and (d.n_posicoes <= 10).all()


def test_dividendo_contado_uma_vez_e_so_para_quem_tinha_na_vespera(cfg):
    for d, recebe in ((T0 + 1, False), (T0 + 2, True), (T0 + 11, True), (T0 + 12, False)):    # entrada em T0+1, saída em T0+11
        b = com_rompimento()
        p = fazer_painel(b.O, b.H, b.L, b.C, b.V, prov=[(d, 0, 1.0, d + 3, "dividendo")])
        r, _, _ = rodar(p, cfg)
        op = r.operacoes.iloc[0]
        assert np.isclose(op.proventos, op.qtd_entrada if recebe else 0)
        assert np.isclose(r.diario.proventos.sum(), r.operacoes.proventos.sum())
