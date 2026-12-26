"""Painel: calendário, defasagem do balanço e empresas que saíram da bolsa."""
import numpy as np
import pandas as pd
import pytest

T = pd.Timestamp


@pytest.fixture
def pn(mod):
    return mod("05_montar_painel")


@pytest.mark.parametrize("sinal, meses, fim", [
    ("2025-11-28", 12, "2026-11-30"), ("2024-02-29", 12, "2025-02-28"), ("2023-02-28", 12, "2024-02-29"),
    ("2019-06-28", 3, "2019-09-30"), ("2020-08-31", 6, "2021-02-28"),
])
def test_horizonte_termina_no_fim_do_mes_certo(pn, sinal, meses, fim):
    assert pn.fim_do_horizonte(T(sinal), meses) == T(fim)


def test_mes_incompleto_nao_vira_sinal(pn):
    dias = pd.bdate_range("2024-01-01", "2024-03-15")
    assert list(pn.fins_de_mes(dias)) == [T("2024-01-31"), T("2024-02-29")]


def test_balanco_so_vale_depois_de_publicado(pn):
    cr = pd.DataFrame({"cik": [1, 1, 2, 3], "adsh": ["velho", "no dia", "ok", "vencido"],
                       "period": pd.to_datetime(["2023-12-31", "2024-03-31", "2024-03-31", "2023-06-30"]),
                       "filed": pd.to_datetime(["2024-02-10", "2024-05-31", "2024-05-30", "2023-08-01"])})
    s = pn.sinais_no_dia(cr, T("2024-05-31")).set_index("cik")["adsh"]
    assert s.to_dict() == {1: "velho", 2: "ok"}  # entregue no próprio dia ainda não vale; vencido sai


def test_escala_do_numero_de_acoes(pn):
    media, capa = pd.Series([100.0, 0.1, np.nan]), pd.Series([110.0, 100.0, 50.0])
    assert pn.acoes_confiaveis(media, capa).tolist() == [100.0, 100.0, 50.0]
    v = pn.corrigir_escala(pd.Series([1e9, 5e6, 5e6]), pd.Series([1e7, 1e8, 1e10]))
    assert v[0] == 1e9 and v[1] == 5e9 and np.isnan(v[2])  # em milhares: x1000; sem solução: sem dado


def test_quem_saiu_da_bolsa_continua_na_amostra(pn, monkeypatch):
    dias = pd.bdate_range("2019-01-01", "2020-07-31")
    viva = pd.DataFrame({"data": dias, "pid": 0, "idx_total": np.linspace(1, 3, len(dias))})
    morta = pd.DataFrame({"data": dias[dias <= "2019-10-15"], "pid": 1})
    morta["idx_total"] = np.linspace(1, 0.05, len(morta))
    p = pd.concat([viva, morta], ignore_index=True)
    p["bruto"], p["volume"], p["split_acum"] = p["idx_total"] * 10, 1e6, 1.0
    foto = pd.DataFrame({"pid": [0, 1], "ticker": ["VIVA", "MORTA"], "name": ["Viva", "Morta"], "cik": [1.0, 2.0]})
    cad = pd.concat([foto.assign(data=T(d)) for d in ("2019-01-31", "2019-06-28")] + [foto.iloc[:1].assign(data=T("2019-12-31"))])
    cr = pd.DataFrame({"cik": [1.0, 2.0], "adsh": ["x", "y"], "name": ["Viva", "Morta"], "sic": "3570", "period": T("2019-03-31"),
                       "filed": T("2019-05-10"), "acoes": 1e8, "acoes_capa": 1e8, "receita_12m": 1e8})
    r = pn.montar(p, cad, cr)
    j = r[r["data"] == T("2019-06-28")].set_index("ticker")
    ult = morta["idx_total"].iloc[-1] / morta.loc[morta["data"] == T("2019-06-28"), "idx_total"].iloc[0] - 1
    assert j.loc["MORTA", "saiu_da_bolsa"] and j.loc["MORTA", "ret_12m"] == pytest.approx(ult)
    assert not j.loc["VIVA", "saiu_da_bolsa"] and j.loc["VIVA", "ret_12m"] > 0
    assert r.loc[r["data"] >= "2019-08-30", "ret_12m"].isna().all()  # sem 12 meses completos, sem resultado


def test_prazos_curtos_contam_pregoes_e_nao_dias_corridos(pn):
    dias = pd.bdate_range("2019-01-01", "2020-07-31")
    k = np.arange(len(dias)) - dias.get_loc("2019-06-28")  # pregões desde a compra
    tarde = np.where(k < 75, 1.0, np.where(k == 75, 2.1, 1.2))                       # dobrou só no 75º pregão, por um dia
    cedo = np.where(k < 30, 1.0, np.where(k < 61, 2.5, np.where(k < 90, 1.0, 0.4)))  # dobrou no 30º; no 90º valia menos da metade
    p = pd.concat([pd.DataFrame({"data": dias, "pid": i, "idx_total": v}) for i, v in enumerate((tarde, cedo))], ignore_index=True)
    p["bruto"], p["volume"], p["split_acum"] = p["idx_total"] * 10, 1e6, 1.0
    cad = pd.DataFrame({"pid": [0, 1], "ticker": ["TARDE", "CEDO"], "name": ["Tarde", "Cedo"], "cik": [1.0, 2.0], "data": T("2019-06-28")})
    cr = pd.DataFrame({"cik": [1.0, 2.0], "adsh": ["x", "y"], "name": ["Tarde", "Cedo"], "sic": "3570", "period": T("2019-03-31"),
                       "filed": T("2019-05-10"), "acoes": 1e8, "acoes_capa": 1e8, "receita_12m": 1e8})
    r = pn.montar(p, cad, cr)
    j = r[r["data"] == T("2019-06-28")].set_index("ticker")
    c = ["pico_60p", "pico_90p", "fundo_60p", "fundo_90p", "pregoes_ate_dobrar", "ret_12m"]
    assert j.loc["TARDE", c].tolist() == pytest.approx([0.0, 1.1, 0.0, 0.0, 75, 0.2])
    assert j.loc["CEDO", c].tolist() == pytest.approx([1.5, 1.5, 0.0, -0.6, 30, -0.6])


def test_codigo_de_outra_empresa_no_cadastro(pn):
    """A Alexion vinha com o código (CIK) da Vanda. "Pharmaceuticals" em comum não basta para serem a mesma empresa."""
    farmas = [(900 + i, f"LAB{i} PHARMACEUTICALS INC") for i in range(15)]
    cr = pd.DataFrame(farmas + [(10, "VANDA PHARMACEUTICALS INC."), (11, "ALEXION PHARMACEUTICALS INC"), (20, "BEL FUSE INC /NJ"), (21, "CYBEROPTICS CORP"), (30, "HP INC"),
                                (40, "COMMVAULT SYSTEMS INC"), (50, "SQUARE, INC."), (50, "BLOCK, INC."), (60, "LIBERTY MEDIA CORP"), (61, "ATLANTA BRAVES HOLDINGS, INC.")], columns=["cik", "name"])
    linhas = [(1, 10, "Alexion Pharmaceuticals Inc"), (2, 20, "Bel Fuse Inc"), (2, 20, "Bel Fuse Inc"), (2, 21, "Bel Fuse Inc"), (3, 30, "HP Inc."),
              (4, 40, "Commault Systems, Inc."), (5, 50, "Block, Inc. Class A"), (6, 10, "Outra Empresa S.A."), (7, 77, "Nunca Entregou Inc"),
              (8, 60, "Liberty Media Corporation Series C Braves"), (8, 60, "Liberty Media Corporation Series C Braves"), (8, 21, "Atlanta Braves Holdings, Inc.")]
    cad = pd.DataFrame(linhas, columns=["pid", "cik", "name"]).assign(ticker=lambda d: "T" + d["pid"].astype(str))
    novo, trocados = pn.corrigir_codigos(cad, cr)
    esperado = [11, 20, 20, 20, 30, 40, 50, np.nan, 77, 60, 60, 61]  # sem quem tenha o mesmo nome, fica sem balanço
    assert np.array_equal(novo["cik"].to_numpy(float), esperado, equal_nan=True) and len(trocados) == 4


def test_um_numero_por_empresa(pn):
    cik = pd.Series([100, 101, 200, 200, 891103, 1800227, 1575189, 891103, np.nan])
    pid = pd.Series([1, 1, 2, 3, 4, 4, 5, 5, 6])
    e = pn.numerar_empresas(cik, pid)
    assert e[0] == e[1]          # a mesma ação trocou de código na SEC (Marvell)
    assert e[2] == e[3]          # duas classes de ação da mesma empresa
    assert e[4] == e[5] != e[6] == e[7]  # a IAC passou o código dela para a Match: são duas empresas
    assert len(set(e)) == 5

