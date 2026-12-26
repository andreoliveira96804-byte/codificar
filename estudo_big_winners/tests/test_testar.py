"""Estatística: grupos, intervalos e um controle negativo (dados sem relação nenhuma)."""
import numpy as np
import pandas as pd
import pytest


@pytest.fixture(scope="module")
def t(mod):
    return mod("06_testar")


def painel_falso(efeito=0.0, meses=40, empresas=300, semente=0):
    """Painel sorteado. `efeito` = retorno extra de quem cresce receita e lucro ao menos 25%."""
    rng = np.random.default_rng(semente)
    datas = pd.date_range("2019-06-30", periods=meses, freq="ME")
    x = pd.MultiIndex.from_product([datas, range(empresas)], names=["data", "cik"]).to_frame(index=False)
    n = len(x)
    x["cresc_receita_q"] = rng.normal(0.1, 0.4, n)
    x["empresa"] = x["cik"]
    x["lucro_q_ant"], x["lucro_q"] = rng.normal(5, 10, n), rng.normal(6, 10, n)
    x["sim_lucro_q"] = (x["lucro_q"] - x["lucro_q_ant"]) / ((x["lucro_q"].abs() + x["lucro_q_ant"].abs()) / 2)
    x["situacao_lucro_q"] = "lucro caiu"
    for c in ("valor_mercado", "vol_anual", "mom_12_1", "p_receita"):
        x[c] = rng.lognormal(size=n)
    bom = (x["cresc_receita_q"] >= 0.25) & (x["lucro_q"] > 0) & ((x["lucro_q_ant"] <= 0) | (x["lucro_q"] >= 1.25 * x["lucro_q_ant"]))
    x["ret_12m"] = rng.normal(0.1, 0.5, n) + efeito * bom
    return x


def test_grupos_do_criterio(t):
    x = pd.DataFrame({"cresc_receita_q": [0.25, 0.25, 0.25, 0.24, 0.10], "lucro_q": [125, 5, -1, 200, 90], "lucro_q_ant": [100, -5, -5, 100, 100]})
    rec, luc = x["cresc_receita_q"] >= 0.25, t.lucro_cresceu(x)
    assert luc.tolist() == [True, True, False, True, False]
    assert (rec & luc).tolist() == [True, True, False, False, False] == t.duplo(x).tolist()
    assert t.lucro_cresceu(x, aceita_virada=False).tolist() == [True, False, False, True, False]


def test_excesso_medio_e_zero_e_limites_inclusivos(t):
    x = painel_falso()
    x.loc[0, "ret_12m"], x.loc[1, "ret_12m"] = 1.0, -0.5
    y = t.preparar(x)
    assert y.groupby("data")["excesso"].mean().abs().max() < 1e-12
    assert y.loc[0, "ganhou"] == 1 and y.loc[1, "perdeu"] == 1


def test_newey_west_sem_defasagem_e_o_teste_t_comum(t):
    y = np.random.default_rng(1).normal(0.3, 1, 200)
    r = t.newey_west(y, 0)
    assert r["media"] == pytest.approx(y.mean())
    assert r["t"] == pytest.approx(y.mean() / (y.std(ddof=1) / 200 ** 0.5), rel=1e-6)


def test_intervalo_reconhece_meses_dependentes(t):
    """Série em que cada valor se repete por 12 meses: há 10 informações, não 120."""
    y = np.repeat(np.random.default_rng(3).normal(size=10), 12)
    baixo, alto = t.ic95(y)
    ingenuo = 2 * 1.96 * y.std(ddof=1) / 120 ** 0.5
    assert alto - baixo > 2 * ingenuo
    assert t.ic95(y) == (baixo, alto)  # semente fixa: mesmo resultado sempre


def test_controle_negativo_nao_acha_efeito_onde_nao_ha(t):
    x = t.preparar(painel_falso(efeito=0.0))
    e = t.medir(t.por_mes(x, x["grupo"] == t.GRUPOS[0], "excesso"))
    assert abs(e["media"]) < 0.03 and e["p"] > 0.05
    assert t.placebo(x, 300)["excesso"]["p"] > 0.05


def test_controle_positivo_acha_efeito_plantado(t):
    x = t.preparar(painel_falso(efeito=0.20))
    e = t.medir(t.por_mes(x, x["grupo"] == t.GRUPOS[0], "excesso"))
    assert 0.14 < e["media"] < 0.21 and e["ic"][0] > 0
    assert t.placebo(x, 300)["excesso"]["p"] < 0.01


def test_testador_reproduz_a_tabela_principal(t, monkeypatch):
    monkeypatch.setattr(t, "LIMITES", [None, 0.25])
    x = t.preparar(painel_falso(efeito=0.1, meses=24, empresas=150))
    g = pd.DataFrame(t.grade_do_testador(x, "todas"))
    li = g[(g["receita_min"] == "25%") & (g["lucro_min"] == "25%") & (g["virada"] == "sim")].iloc[0]
    tb = t.tabela(x, "grupo").set_index("faixa").loc[t.GRUPOS[0]]
    for a, b in (("dobrou", "ganhou"), ("caiu_50", "perdeu"), ("retorno_medio", "media"), ("retorno_mediano", "mediana"),
                 ("excesso", "excesso"), ("excesso_min", "excesso_min"), ("observacoes", "empresa_mes")):
        assert li[a] == pytest.approx(tb[b]), a
    assert g[[d[0] for d in t.DESFECHOS]].sum(axis=1).to_numpy() == pytest.approx(1)


def test_lista_das_que_dobraram_e_cruzamento_das_faixas(t):
    x = painel_falso(meses=6, empresas=40)
    x["pid"], x["ticker"], x["name"], x["filed"], x["preco"], x["cresc_lucro_q"] = x["cik"], "T" + x["cik"].astype(str), "Empresa", x["data"], 10.0, 0.1
    x["situacao_lucro_q"] = np.random.default_rng(5).choice(t.ORDEM_LUCRO, len(x))
    x[["ret_12m", "pico_60p", "fundo_60p", "pico_90p", "fundo_90p"]], x["pregoes_ate_dobrar"] = 0.0, 50
    x.loc[x["cik"] == 7, "ret_12m"] = [0.2, 1.0, 3.0, 3.0, 1.5, -0.9]  # dobrou em 4 meses; o melhor resultado se repete
    x.loc[(x["cik"] == 8) & (x["data"] == x["data"].max()), "ret_12m"] = 1.2
    x.loc[(x["cik"] == 9) & (x["data"] == x["data"].min()), ["pico_60p", "pico_90p", "fundo_90p"]] = 1.3, 1.6, -0.6  # dobrou rápido e devolveu
    x["pico_12m"] = x[["ret_12m", "pico_90p"]].max(axis=1)
    y = t.preparar(x)
    lista = t.dobraram(y, pd.Series({7: "NOVO", 8: "T8", 9: "T9"}))
    d = lista[lista["prazo"] == "12 meses"]
    assert d["ticker"].tolist() == ["T7", "T8"] and d["alta"].tolist() == [3.0, 1.2]  # uma linha por empresa, da maior alta para a menor
    assert d["data"].iloc[0] == sorted(x["data"].unique())[2] and d["meses_que_dobrou"].tolist() == [4, 1]  # empate: fica o mês mais antigo
    assert d["ticker_depois"].iloc[0] == "NOVO" and pd.isna(d["ticker_depois"].iloc[1])
    curtos = lista[lista["prazo"] != "12 meses"]
    assert curtos["ticker"].tolist() == ["T9", "T9"] and curtos["alta"].tolist() == [1.3, 1.6]
    cruz = t.cruzar_faixas(y, lista)
    for prazo, empresas, compras, caiu in (("60 pregões", 1, 1, 0), ("90 pregões", 1, 1, 1), ("12 meses", 2, 5, 1)):
        c = cruz[cruz["prazo"] == prazo].set_index(["faixa_receita", "faixa_lucro"])
        assert c.loc[("todas", "todas"), ["empresas_que_dobraram", "compras"]].tolist() == [empresas, len(y)]
        assert c.loc[("todas", "todas"), ["ganhou", "perdeu"]].tolist() == pytest.approx([compras / len(y), caiu / len(y)])
        miolo = c[(c.index.get_level_values(0) != "todas") & (c.index.get_level_values(1) != "todas")]
        assert miolo["compras"].sum() == len(y) and miolo["empresas_que_dobraram"].sum() == empresas
    r = t.resumo_dos_prazos(y, lista, cruz)
    assert r["60 pregões"]["ainda_o_dobro_em_12m"] == 0 and r["12 meses"]["ainda_o_dobro_em_12m"] == 1
    assert r["em algum momento dos 12 meses"]["empresas"] == 3


def test_nome_curto(mod):
    casos = {"Stitch Fix, Inc. Class A Common Stock": "Stitch Fix", "MGM RESORTS INTERNATIONAL": "MGM Resorts International", "GameStop Corp. Class A": "GameStop",
             "WORTHINGTON INDUSTRIES, INC. COMMON SHARES": "Worthington Industries", "TechnipFMC plc Ordinary Share": "TechnipFMC", "The Timken Company": "Timken",
             "M/I Homes, Inc.": "M/I Homes", "Bed Bath & Beyond Inc": "Bed Bath & Beyond", "Tilray, Inc. Class 2": "Tilray", "KB Home": "KB Home",
             "Titan International, Inc.(Delaware)": "Titan International", "FuelCell Energy Inc NEW Common Stock": "FuelCell Energy",
             "THE RUBICON PROJECT, INC.": "Rubicon Project", "FIVE9, INC.": "Five9", "Andersons Inc/The": "Andersons", "Horizon Therapeutics Public Limited Company": "Horizon Therapeutics"}
    f = mod("07_exportar_relatorio").nome_curto
    assert {k: f(k) for k in casos} == casos

