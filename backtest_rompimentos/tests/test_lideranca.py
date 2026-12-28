import numpy as np
import pandas as pd

from rompimentos import lideranca as li


def test_forca_relativa_so_usa_o_passado_e_segue_a_definicao():
    r = np.random.default_rng(3)
    a, e = (50 * np.exp(np.cumsum(r.normal(0, .02, (200, 2)), axis=0)) for _ in range(2))
    a[90:95, 1] = np.nan
    cima, lider = li.forca(a, e)
    x, m = a[:, 0] / e[:, 0], [a[0, 0] / e[0, 0]]
    for v in x[1:]:
        m.append(v * 2 / 22 + m[-1] * 20 / 22)
    m = np.array(m)
    assert (cima[:, 0] == (x > m)).all() and (lider[5:, 0] == ((x > m)[5:] & (m[5:] > m[:-5]))).all() and not lider[:5, 0].any()
    assert not cima[90:95, 1].any()
    b = a.copy()
    b[150:] *= 3
    assert np.array_equal(li.forca(b, e)[1][:150], lider[:150])


def test_setor_pelo_codigo_e_faixa_mais_especifica():
    assert [li.etf_do_sic(x) for x in (3674, 2836, 6022, 6798, 7372, 7371, 3711, 9999, np.nan)] == ["SOXX", "XBI", "KRE", "XLRE", "IGV", "CLOU", "XLY", "SPY", "SPY"]


def test_precos_do_etf_sem_salto_no_desdobramento(tmp_path, monkeypatch):
    monkeypatch.setattr(li, "DADOS", tmp_path)
    (tmp_path / "brutos" / "diario").mkdir(parents=True)
    for d, c in (("2024-01-02", 300.0), ("2024-01-03", 100.0)):
        pd.DataFrame(dict(ticker=["AAA", "SPY"], fechamento=[c, 400.0])).to_parquet(tmp_path / "brutos" / "diario" / f"{d}.parquet")
    pd.DataFrame(dict(ticker=["AAA"], execution_date=["2024-01-03"], split_from=[1.0], split_to=[3.0])).to_parquet(tmp_path / "brutos" / "splits_v1.parquet")
    c = li.precos_etf(np.array(["2024-01-02", "2024-01-03"]), ["AAA", "SPY"])
    assert c.AAA.tolist() == [100, 100] and c.SPY.tolist() == [400, 400]
