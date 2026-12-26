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


@pytest.fixture(scope="module")
def diario(mod, tmp_path_factory):
    m = mod("04_montar_retornos")
    raiz = tmp_path_factory.mktemp("dados")
    for p in ("cadastro", "eventos", "precos/bruto", "precos/ajustado"):
        (raiz / p).mkdir(parents=True)
    acoes = _acoes()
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
    pd.DataFrame({"ticker": ["GRUP", "NORM"], "execution_date": ["2022-09-12", "2022-11-01"], "split_from": [20, 10], "split_to": [1, 1]}
                 ).to_parquet(raiz / "eventos/desdobramentos_2022.parquet")  # o da NORM não aconteceu
    pd.DataFrame({"ticker": ["NORM"], "ex_dividend_date": ["2022-06-15"], "cash_amount": [1.0], "currency": ["USD"]}
                 ).to_parquet(raiz / "eventos/dividendos_2022.parquet")
    antigo, m.DADOS = m.DADOS, raiz
    try:
        p, diag = m.montar_diario(m.encadear(m.carregar_cadastro()))
    finally:
        m.DADOS = antigo
    return p, diag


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
