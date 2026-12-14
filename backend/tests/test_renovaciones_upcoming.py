import asyncio
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from services import renovaciones


class _Query:
    def __init__(self, rows):
        self.rows = rows
        self.filters = []

    def join(self, *_args, **_kwargs):
        return self

    def filter(self, *args, **_kwargs):
        self.filters.extend(args)
        return self

    def all(self):
        return self.rows


class UpcomingRenewalsTests(unittest.TestCase):
    def test_metlife_vida_and_gmm_include_client_rfc(self):
        client = SimpleNamespace(
            full_name="Cliente Prueba",
            rfc="RFC010101AAA",
            email="cliente@example.com",
        )
        common_policy = {
            "client": client,
            "effective_start_date": date(2026, 1, 1),
            "effective_end_date": date(2026, 12, 31),
            "payment_frequency": "mensual",
            "premium_amount": 12000,
            "document_link": "https://drive.google.com/drive/folders/example",
            "insurer_id": "metlife",
        }
        vida_policy = SimpleNamespace(
            **common_policy,
            policy_number="VIDA-1",
            product_id="prod_met_vida",
        )
        gmm_policy = SimpleNamespace(
            **common_policy,
            policy_number="GMM-1",
            product_id="prod_met_gmm",
        )
        rows = [
            SimpleNamespace(
                original_policy=vida_policy,
                renewal_deadline=date(2026, 10, 1),
                insurer_response="",
                paid_until=None,
            ),
            SimpleNamespace(
                original_policy=gmm_policy,
                renewal_deadline=date(2026, 10, 2),
                insurer_response="",
                paid_until=date(2026, 9, 30),
            ),
        ]
        db = MagicMock()
        query = _Query(rows)
        db.query.return_value = query

        with (
            patch.object(renovaciones, "SessionLocal", return_value=db),
            patch.object(renovaciones, "metlife_gmm_agents", return_value={
                ("GMM-1", "2026-10-02"): {"AGENTE": "00008589", "NOMBRE": "Agente", "PROMOTORIA_KC": "CELAVI", "PAGADO_HASTA_BASE": "2026-08-30"}}),
            patch.object(renovaciones, "portal_collection_index", return_value={
                ("GMM-1", "2026-10-02"): {"paid_until": "2026-09-30", "checked_at": "2026-09-14T12:00:00+00:00"}}),
            patch.object(renovaciones, "metlife_vida_agents", return_value={
                ("VIDA-1", "2026-10-01"): {"AGENTE": "00008589", "NOMBRE": "Agente"}}),
            patch.object(renovaciones, "promotoria_by_agent_key", return_value={"8589": "TAIICO"}),
        ):
            result = asyncio.run(
                renovaciones.get_upcoming_renewals(
                    start_date="2026-09-01",
                    end_date="2026-11-01",
                    insurer="Metlife",
                    type="ALL",
                    profile=SimpleNamespace(is_agent=False, is_central_admin=True),
                )
            )

        self.assertEqual([row["RFC"] for row in result], ["RFC010101AAA", "RFC010101AAA"])
        self.assertEqual([row["PROMOTORIA"] for row in result], ["TAIICO", "TAIICO"])
        self.assertEqual([row["PROMOTORIA_KC"] for row in result], ["", "CELAVI"])
        self.assertEqual(query.filters[0].right.value, date(2026, 9, 1))
        self.assertEqual(query.filters[1].right.value, date(2026, 11, 1))
        self.assertEqual(result[1]["PAGADO_HASTA_BASE"], "2026-08-30")
        self.assertEqual(result[1]["PAGADOHASTA"], "2026-09-30")
        self.assertEqual(result[1]["ULTIMA_CONSULTA_PORTAL"], "2026-09-14 12:00")
        db.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
