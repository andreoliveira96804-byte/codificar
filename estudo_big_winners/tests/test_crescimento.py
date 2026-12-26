"""Crescimento: bases negativas, 4º trimestre calculado e nenhuma informação do futuro."""
import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def cr(mod):
    return mod("03_montar_crescimento")


def test_percentual_so_existe_com_base_positiva(cr):
    r = cr.crescimento([150, 50, 50, 50], [100, 100, -10, 0])
    assert r[0] == pytest.approx(0.5) and r[1] == pytest.approx(-0.5)
    assert np.isnan(r[2]) and np.isnan(r[3])


def test_medida_simetrica_funciona_com_prejuizo(cr):
    r = cr.crescimento_simetrico([10, -10, 200, -50, 0], [-10, 10, 100, -100, 0])
    assert r[:4] == pytest.approx([2, -2, 2 / 3, 2 / 3])
    assert np.isnan(r[4])


@pytest.mark.parametrize("atual, antes, esperado", [
    (10, -5, "virou lucro"), (-5, 10, "virou prejuízo"), (0, 10, "virou prejuízo"), (-5, -10, "prejuízo menor"),
    (-10, -5, "prejuízo maior ou igual"), (90, 100, "lucro caiu"), (110, 100, "lucro subiu até 25%"),
    (125, 100, "lucro subiu 25% a 100%"), (200, 100, "lucro mais que dobrou"), (np.nan, 100, ""),
])
def test_situacao_do_lucro(cr, atual, antes, esperado):
    assert cr.situacao_lucro([atual], [antes])[0] == esperado


def _doc(adsh, form, fp, period, filed, valores, tag):
    """Um balanço de mentira. valores = {(fim do período, nº de trimestres): valor}"""
    return [dict(adsh=adsh, tag=tag, ddate=d, qtrs=q, uom="USD", value=float(v), cik=1, name="ACME", sic="3570", form=form,
                 period=period, fy="2023", fp=fp, filed=filed, accepted=str(filed), na_dre=True) for (d, q), v in valores.items()]


def _empresa():
    """Receita por trimestre: 2022 = 10, 20, 30, 40 (ano 100); 2023 = 15, 30, 45, 80 (ano 170)."""
    linhas = []
    for tag, k in (("Revenues", 1), ("NetIncomeLoss", 0.1)):
        def d(*a, **v):
            linhas.extend(_doc(*a, {c: x * k for c, x in v["v"].items()}, tag))
        d("a3", "10-Q", "Q3", 20220930, 20221101, v={(20220930, 1): 30, (20220930, 3): 60, (20210930, 1): 15, (20210930, 3): 30})
        d("a4", "10-K", "FY", 20221231, 20230215, v={(20221231, 4): 100, (20211231, 4): 50})
        d("b1", "10-Q", "Q1", 20230331, 20230501, v={(20230331, 1): 15, (20220331, 1): 10})
        d("b3", "10-Q", "Q3", 20230930, 20231101, v={(20230930, 1): 45, (20230930, 3): 90, (20220930, 1): 30, (20220930, 3): 60})
        d("b4", "10-K", "FY", 20231231, 20240215, v={(20231231, 4): 170, (20221231, 4): 100})
    return pd.DataFrame(linhas)


def test_quarto_trimestre_e_ano_menos_nove_meses(cr):
    r = cr.montar(_empresa()).set_index("adsh")
    assert r.loc["b4", ["receita_q", "receita_q_ant"]].tolist() == [80, 40]
    assert r.loc["b4", "cresc_receita_q"] == pytest.approx(1.0)
    assert r.loc["b4", "cresc_receita_12m"] == pytest.approx(0.7)
    assert r.loc["b4", "lucro_q"] == pytest.approx(8)


def test_doze_meses_no_meio_do_ano(cr):
    r = cr.montar(_empresa()).set_index("adsh")
    # ano 2022 (100) + 9 meses de 2023 (90) - 9 meses de 2022 (60)
    assert r.loc["b3", "receita_12m"] == pytest.approx(130)
    assert r.loc["b3", "cresc_receita_q"] == pytest.approx(0.5)


def test_nao_usa_documento_entregue_depois(cr):
    """Se o balanço do 3º trimestre só foi entregue DEPOIS do anual, o 4º trimestre não pode ser calculado."""
    df = _empresa()
    df.loc[df["adsh"] == "b3", "filed"] = 20240301
    r = cr.montar(df).set_index("adsh")
    assert np.isnan(r.loc["b4", "receita_q"])
    assert r.loc["b4", "receita_12m"] == 170  # o ano completo está no próprio documento
