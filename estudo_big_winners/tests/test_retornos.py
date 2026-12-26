"""Retornos: uma bolsa de mentira com as armadilhas que criam (ou escondem) big winners falsos."""
import numpy as np
import pandas as pd
import pytest

DIAS = pd.bdate_range("2021-12-27", "2023-03-31")
T = pd.Timestamp


def _acoes():
    """ticker, cik, figi, preço bruto e preço ajustado por dia (NaN = não negociou)."""
    d, um = DIAS, np.ones(len(DIAS))
    na = lambda v, cond: np.where(cond, v, np.nan)  # noqa: E731
    norm = np.where(d < T("2022-06-15"), 100.0, 99.0)  # caiu US$ 1 no dia em que pagou US$ 1 de dividendo
    sub = np.linspace(50, 75, len(d))
    grup = np.where(d < T("2022-09-12"), 1.0, 20.0)  # grupamento de 20 ações em 1
    morre = np.linspace(10, 0.5, (d <= T("2022-10-14")).sum())
    return [
        ("NORM", 1, "F1", norm, norm),
        ("OLD", 2, "F2", na(sub, d < T("2022-07-18")), None),
        ("NEW", 2, "F2", na(sub, d >= T("2022-07-18")), None),
        ("GRUP", 3, "F3", grup, 20 * um),
        ("DEAD", 4, "F4", np.r_[morre, np.full(len(d) - len(morre), np.nan)], None),
        ("RECY", 5, "F5", na(5 * um, d <= T("2022-05-13")), None),
        ("RECY", 6, "F6", na(80 * um, d >= T("2022-08-01")), None),
    ]


def _montar(m, raiz, acoes, desdobramentos, dividendos, conferidos):
    """Grava a bolsa de mentira em disco, como o passo 1 faria, e roda o passo 4 inteiro sobre ela."""
    for p in ("cadastro", "eventos", "precos/bruto", "precos/ajustado"):
        (raiz / p).mkdir(parents=True)
    for i, dia in enumerate(DIAS):
        vivos = [(t, b[i], (b if a is None else a)[i]) for t, _, _, b, a in acoes if np.isfinite(b[i])]
        t = pd.DataFrame(vivos, columns=["ticker", "bruto", "aj"])
        t[["ticker", "bruto"]].rename(columns={"bruto": "fechamento"}).assign(volume=1e6).to_parquet(raiz / f"precos/bruto/{dia.date()}.parquet")
        t[["ticker", "aj"]].rename(columns={"aj": "fechamento"}).to_parquet(raiz / f"precos/ajustado/{dia.date()}.parquet")
    fotos = [DIAS[0]] + list(pd.Series(DIAS).groupby(DIAS.to_period("M")).max())
    for dia in fotos:
        i = DIAS.get_loc(dia)
        pd.DataFrame([dict(ticker=t, name=f"Empresa {c}", type="CS", primary_exchange="XNYS", cik=str(c), composite_figi=f, share_class_figi=f)
                      for t, c, f, b, _ in acoes if np.isfinite(b[i])]).to_parquet(raiz / f"cadastro/{dia.date()}.parquet")
    pd.DataFrame(desdobramentos, columns=["ticker", "execution_date", "split_from", "split_to"]).to_parquet(raiz / "eventos/desdobramentos_2022.parquet")
    pd.DataFrame(dividendos, columns=["ticker", "ex_dividend_date", "cash_amount", "currency"]).to_parquet(raiz / "eventos/dividendos_2022.parquet")
    (raiz / "conferidos.csv").write_text("tipo,data,ticker,destino,quantidade,preco,grupamento,nota\n" + conferidos)
    antigos, m.DADOS, m.CONFERIDOS = (m.DADOS, m.CONFERIDOS), raiz, raiz / "conferidos.csv"
    try:
        return m.montar_diario(m.encadear(m.carregar_cadastro()))
    finally:
        m.DADOS, m.CONFERIDOS = antigos


@pytest.fixture(scope="module")
def diario(mod, tmp_path_factory):
    return _montar(mod("04_montar_retornos"), tmp_path_factory.mktemp("dados"), _acoes(),
                   [("GRUP", "2022-09-12", 20, 1), ("NORM", "2022-11-01", 10, 1)],  # o da NORM não aconteceu
                   [("NORM", "2022-06-15", 1.0, "USD")], "")


CISAO = T("2022-08-15")


@pytest.fixture(scope="module", params=[True, False], ids=["com o arquivo", "sem o arquivo"])
def corrigido(request, mod, tmp_path_factory):
    d, um = DIAS, np.ones(len(DIAS))
    antes = d < CISAO
    morre = np.linspace(2, 1, antes.sum())
    so = lambda v, cond: np.where(cond, v * um, np.nan)  # noqa: E731
    acoes = [
        ("NORM", 1, "F1", 100 * um, None),
        ("FALE", 7, "F7", np.r_[morre, np.full((~antes).sum(), 20.0)], None),
        # no cadastro, os códigos ficaram com o ticker, e não com a empresa
        ("MAE", 8, "F8", so(100, antes), None), ("MAE", 8, "F8", so(60, ~antes), None), ("MAE2", 9, "F9", so(70, ~antes), None),
        ("CASH", 10, "F10", np.where(antes, 50.0, 38.0), None),
        ("GCIS", 11, "F11", np.where(antes, 20.0, 45.0), None),
        ("MUDA", 12, "F12", np.where(antes, 30.0, 24.0), None),
        ("VELH", 13, "F13", so(10, antes), None), ("NOVA", 14, "F14", so(5, ~antes), None),  # fusão: 1 da velha virou 2 da nova
        # entregaram bônus de subscrição, e a base registrou como desdobramento (2 por 1 e 8 por 7)
        ("BONU", 15, "F15", 10 * um, np.where(antes, 5.0, 10.0)), ("PEQU", 16, "F16", 10 * um, np.where(antes, 8.75, 10.0)),
    ]
    conferidos = """encerrada,2022-08-15,FALE,,,,,
continua,2022-08-15,MAE,MAE2,,,,
continua,2022-08-15,VELH,NOVA,,,,
entrega,2022-08-15,MAE2,MAE,0.5,,,
entrega,2022-08-15,NOVA,USD,0,,2,
entrega,2022-08-15,CASH,USD,12,,,
entrega,2022-08-15,GCIS,USD,5,,0.333333333,
entrega,2022-08-15,MUDA,XXXX,1,,,
entrega,2022-08-15,PEQU,USD,0,,1,
"""
    p, diag = _montar(mod("04_montar_retornos"), tmp_path_factory.mktemp("dados"), acoes, [("NORM", "2022-11-01", 10, 1), ("BONU", "2022-08-15", 1, 2), ("PEQU", "2022-08-15", 7, 8)],
                      [("NORM", "2022-06-15", 0.01, "USD")], conferidos if request.param else "")
    return p, diag, request.param


def _final(p, ticker):
    g = p[p["pid"].isin(p.loc[p["ticker"] == ticker, "pid"].unique())]
    return g.groupby("pid")["idx_total"].last()


def test_dividendo_entra_no_retorno(diario):
    assert _final(diario[0], "NORM").tolist() == pytest.approx([1.0])  # caiu 1, recebeu 1


def test_desdobramento_que_nao_mexeu_no_preco_e_ignorado(diario):
    p, diag = diario
    assert diag["splits_sem_reacao_no_preco_ignorados"] == 1
    assert (p.loc[p["ticker"] == "NORM", "split"] == 1).all()


def test_troca_de_ticker_mantem_a_mesma_acao(diario):
    p = diario[0]
    f = _final(p, "NEW")
    assert len(f) == 1 and f.iloc[0] == pytest.approx(1.5)
    assert set(p.loc[p["pid"] == f.index[0], "ticker"]) == {"OLD", "NEW"}


def test_grupamento_nao_vira_big_winner(diario):
    assert _final(diario[0], "GRUP").tolist() == pytest.approx([1.0])  # sem o ajuste pareceria +1.900%


def test_ticker_reciclado_sao_duas_empresas(diario):
    f = _final(diario[0], "RECY")
    assert len(f) == 2 and f.tolist() == pytest.approx([1.0, 1.0])  # juntas pareceriam +1.500%


def test_falencia_termina_no_ultimo_preco(diario):
    p = diario[0]
    g = p[p["ticker"] == "DEAD"]
    assert g["data"].max() == T("2022-10-14") and g["idx_total"].iloc[-1] == pytest.approx(0.05)


# ---------------------------------------------------------------- eventos conferidos um a um (eventos_conferidos.csv)
# cada caso roda também sem o arquivo, para provar que a armadilha existe
def test_acao_cancelada_na_recuperacao_judicial(corrigido):
    """A antiga caiu de US$ 2 para US$ 1 e foi cancelada; a nova estreou a US$ 20 com o mesmo ticker."""
    p, _, com = corrigido
    assert sorted(_final(p, "FALE")) == pytest.approx([0.5, 1.0] if com else [10.0])  # sem o corte: +900% de mentira


def test_ticker_herdado_pela_empresa_separada(corrigido):
    """MAE virou MAE2 e entregou meia ação da filha, que ficou com o ticker MAE: 100 = 70 + 0,5 x 60."""
    p, _, com = corrigido
    mae, filha = (p.loc[(p["ticker"] == "MAE") & c, "pid"].unique() for c in (p["data"] < CISAO, p["data"] >= CISAO))
    assert len(mae) == len(filha) == 1
    if com:
        assert mae[0] != filha[0] and p.loc[p["ticker"] == "MAE2", "pid"].unique().tolist() == [mae[0]]
        assert [p[p["pid"] == k]["idx_total"].iloc[-1] for k in (mae[0], filha[0])] == pytest.approx([1.0, 1.0])
    else:
        assert mae[0] == filha[0] and p[p["pid"] == mae[0]]["idx_total"].iloc[-1] == pytest.approx(0.6)  # queda de mentira


def test_empresa_que_virou_outra_companhia(corrigido):
    p, _, com = corrigido
    assert _final(p, "NOVA").tolist() == pytest.approx([1.0]) and len(_final(p, "VELH")) == 1
    assert (p.loc[p["ticker"] == "VELH", "pid"].iloc[0] == p.loc[p["ticker"] == "NOVA", "pid"].iloc[0]) == com  # sem o arquivo, a história para


def test_entrega_em_dinheiro_com_grupamento_e_sem_preco(corrigido):
    p, diag, com = corrigido
    fim = {t: _final(p, t).tolist() for t in ("CASH", "GCIS", "MUDA")}
    assert fim["CASH"] == pytest.approx([1.0 if com else 38 / 50])  # 50 = 38 + 12 em dinheiro
    assert fim["GCIS"] == pytest.approx([1.0 if com else 45 / 20])  # 3 ações de 20 viraram 1 de 45, e cada antiga recebeu 5
    assert fim["MUDA"] == pytest.approx([1.0 if com else 24 / 30])  # recebeu algo sem preço conhecido: dia no zero a zero
    if com:
        assert diag["entregas_de_acoes_ou_dinheiro_somadas"] == "6 dias; dia neutro por falta de preço: MUDA"


def test_desdobramento_que_so_existe_na_base(corrigido):
    p, _, com = corrigido
    assert _final(p, "BONU").tolist() == pytest.approx([1.0])  # o preço não se mexeu: vale o preço, não o registro
    assert _final(p, "PEQU").tolist() == pytest.approx([1.0 if com else 8 / 7])  # pequeno demais para o preço denunciar: só pelo arquivo


def test_arquivo_de_eventos_conferidos_e_coerente(mod):
    ev = mod("04_montar_retornos").carregar_conferidos()
    assert set(ev["tipo"]) == {"encerrada", "continua", "entrega"} and not ev.duplicated(["data", "ticker", "destino"]).any()
    e = ev[ev["tipo"] == "entrega"]
    assert e["destino"].notna().all() and (e["quantidade"] >= 0).all() and (e["grupamento"].dropna() > 0).all()
    assert ((e["quantidade"] > 0) | e["grupamento"].notna()).all()
    assert ev.loc[ev["tipo"] == "continua", "destino"].notna().all()
