import numpy as np
import pandas as pd

from rompimentos import balancos as B, crescimento as cr

L = [("2023-01-01", "2023-03-31", 100, "2023-05-01"), ("2023-04-01", "2023-06-30", 100, "2023-08-01"), ("2023-07-01", "2023-09-30", 100, "2023-11-01"), ("2023-01-01", "2023-09-30", 300, "2023-11-01"),
     ("2023-01-01", "2023-12-31", 450, "2024-02-20"), ("2024-01-01", "2024-03-31", 130, "2024-05-01"), ("2023-01-01", "2023-03-31", 104, "2024-05-01"), ("2024-04-01", "2024-06-30", 180, "2024-08-01")]


def _fatos(campo="receita", conta="Revenues", linhas=L):
    return pd.DataFrame([dict(cik="1", campo=campo, conta=conta, ini=a, fim=b, valor=float(v), publicado=d) for a, b, v, d in linhas])


def test_quarto_trimestre_e_so_o_publicado():
    t = B.trimestres(_fatos())
    assert t[t.fim == "2023-12-31"].valor.tolist() == [150]
    c = B.crescimento(t).set_index("publicado")
    assert (c.loc["2024-05-01", ["atual", "ano_antes"]] == [130, 104]).all()     # base corrigida no mesmo balanço
    assert (c.loc["2024-08-01", ["atual", "ano_antes", "anterior", "anterior_ano_antes"]] == [180, 100, 130, 104]).all()
    curto = B.crescimento(B.trimestres(_fatos(linhas=L[:-1])))
    pd.testing.assert_frame_equal(curto, c.reset_index()[curto.columns].iloc[: len(curto)])     # balanço futuro não muda o passado


def test_taxa_e_filtro_no_dia():
    assert B.taxa([2, 1, -1, np.nan, 3], [1, -1, -2, 1, 2]).tolist()[:3] == [1, np.inf, -1]
    c = B.crescimento(B.trimestres(pd.concat([_fatos(), _fatos("lucro", "NetIncomeLoss", [(a, b, v - 120, d) for a, b, v, d in L])])))
    datas = np.array(["2024-04-30", "2024-05-01", "2024-08-01", "2025-06-30"])
    s = cr.juntar(pd.DataFrame(dict(t=[0, 1, 2, 3])), datas, np.array(["1"] * 4), c)
    assert np.isnan(s.receita[0]) and np.isclose(s.receita[1], .25) and np.isclose(s.receita[2], .8) and np.isnan(s.receita[3])
    f = cr.filtros(s)
    assert f["principal"].tolist() == [False, True, True, False] and f["acelerando"].tolist() == [False, False, True, False]
