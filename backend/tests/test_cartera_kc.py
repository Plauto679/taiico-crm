from types import SimpleNamespace

from openpyxl import Workbook

from services import cartera


def write_report(path, branch, rows, with_kc=True):
    book = Workbook()
    sheet = book.active
    sheet.title = branch
    columns = ["NPOLIZA", "POLORIG"] if branch == "GMM" else ["POLIZA_ACTUAL", "POLIZA_ORIGEN"]
    sheet.append(columns + (["Promotoria KC "] if with_kc else []))
    for row in rows:
        sheet.append(row)
    book.save(path)
    book.close()


def test_applied_kc_by_branch_without_mutating_cached_policies(tmp_path, monkeypatch):
    gmm, vida = tmp_path / "gmm.xlsx", tmp_path / "vida.xlsx"
    monkeypatch.setattr(cartera, "METLIFE_PATHS", {"RENOVACIONES_GMM": gmm, "RENOVACIONES_VIDA": vida})
    write_report(vida, "Vida", [["0000000123", 44, "CELAVI"]])
    write_report(gmm, "GMM", [[123, 44]], with_kc=False)
    rows = [
        dict(policy_type="VIDA", policy_number="123"),
        dict(policy_type="GMM", policy_number="123"),
        dict(policy_type="GMM", policy_number="44"),
        dict(policy_type="GMM", policy_number="44", current_policy_number="456"),
        dict(policy_type="GMM", policy_number="999"),
    ]
    assert [r["promotoria_kc"] for r in cartera._with_metlife_kc(rows)] == ["CELAVI", "", "", "", ""]
    write_report(gmm, "GMM", [[123, "00044", "TAIICO"], [456, "00044", "EKILIBRA"]])
    assert [r["promotoria_kc"] for r in cartera._with_metlife_kc(rows)] == ["CELAVI", "TAIICO", "", "EKILIBRA", ""]
    assert all("promotoria_kc" not in row for row in rows)


def test_enrichment_only_for_visible_metlife_policies(monkeypatch):
    rows = [dict(policy_number="A"), dict(policy_number="B")]
    monkeypatch.setattr(cartera.data_cache, "get_or_load", lambda *a, **kw: SimpleNamespace(value=rows))
    monkeypatch.setattr(cartera, "profile_allows_insurer", lambda *a: True)
    monkeypatch.setattr(cartera, "profile_allows_policy", lambda profile, number: number == "A")
    seen = []
    def enrich(visible):
        seen.extend(visible)
        return visible
    monkeypatch.setattr(cartera, "_with_metlife_kc", enrich)
    for insurer in ("SURA", "AARCO", "Metlife"):
        assert cartera.get_cartera_data(insurer, "ALL", None) == rows[:1]
    assert seen == rows[:1]


def test_cartera_receives_only_metlife_timestamps(monkeypatch):
    from services import base_loads
    receipt = {'filename': 'private.xlsx', 'promotorias_kc': {'KC': 12}, 'applied_at': '2026-12-14T17:25:00Z'}
    monkeypatch.setattr(base_loads, 'latest_base_loads', lambda profile: {'gmm': None, 'vida': receipt, 'aarco': receipt})
    monkeypatch.setattr(cartera, 'profile_allows_insurer', lambda profile, insurer: profile)
    assert cartera.metlife_updates(False) == {}
    assert cartera.metlife_updates(True) == {'VIDA': receipt['applied_at'], 'GMM': None}
