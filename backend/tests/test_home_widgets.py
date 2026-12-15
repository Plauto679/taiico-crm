import unittest
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import HomeWidgetPreference
from services.auth import AccessProfile
from services.home_widgets import HomeWidgetPayload, get_home_widgets, set_home_widgets


def profile(username: str, permissions: dict[str, str]) -> AccessProfile:
    return AccessProfile(
        username=username,
        role="admin",
        promotorias=("TAIICO",),
        rfc="",
        aseguradoras=(),
        module_permissions=permissions,
    )


class HomeWidgetTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        HomeWidgetPreference.__table__.create(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.session_patch = patch("services.home_widgets.SessionLocal", self.Session)
        self.session_patch.start()

    def tearDown(self):
        self.session_patch.stop()
        self.engine.dispose()

    def test_default_cards_include_finanzas_only_when_permitted(self):
        finance_user = profile("finance@example.com", {"finanzas": "lectura", "clientes": "lectura"})
        other_user = profile("other@example.com", {"clientes": "lectura"})

        self.assertEqual(get_home_widgets(finance_user)["selected"], ["clientes", "finanzas"])
        self.assertEqual(get_home_widgets(other_user)["selected"], ["clientes"])

    def test_selection_persists_per_user_and_keeps_order(self):
        first = profile("first@example.com", {"finanzas": "lectura", "clientes": "lectura"})
        second = profile("second@example.com", {"finanzas": "lectura", "clientes": "lectura"})

        set_home_widgets(HomeWidgetPayload(module_keys=["finanzas", "clientes"]), first)
        set_home_widgets(HomeWidgetPayload(module_keys=["clientes"]), second)

        self.assertEqual(get_home_widgets(first)["selected"], ["finanzas", "clientes"])
        self.assertEqual(get_home_widgets(second)["selected"], ["clientes"])

    def test_removed_permission_cannot_expose_saved_card(self):
        original = profile("user@example.com", {"finanzas": "lectura", "clientes": "lectura"})
        restricted = profile("user@example.com", {"clientes": "lectura"})
        set_home_widgets(HomeWidgetPayload(module_keys=["finanzas", "clientes"]), original)

        self.assertEqual(get_home_widgets(restricted)["selected"], ["clientes"])
        with self.assertRaises(HTTPException) as error:
            set_home_widgets(HomeWidgetPayload(module_keys=["finanzas"]), restricted)
        self.assertEqual(error.exception.status_code, 403)

    @patch.dict("os.environ", {"MESA_OWNER_USERNAME": "owner@example.com", "MESA_OPERATOR_USERNAMES": ""})
    def test_mesa_card_requires_mesa_access_and_persists(self):
        owner = profile("owner@example.com", {"pendientes": "lectura"})
        other = profile("other@example.com", {"pendientes": "ninguno"})
        self.assertIn("mesa_control", get_home_widgets(owner)["selected"])
        self.assertNotIn("mesa_control", get_home_widgets(other)["allowed"])
        set_home_widgets(HomeWidgetPayload(module_keys=["mesa_control", "pendientes"]), owner)
        self.assertEqual(get_home_widgets(owner)["selected"], ["mesa_control", "pendientes"])
        with self.assertRaises(HTTPException) as error:
            set_home_widgets(HomeWidgetPayload(module_keys=["mesa_control"]), other)
        self.assertEqual(error.exception.status_code, 403)
        with patch.dict("os.environ", {"MESA_OWNER_USERNAME": "new-owner@example.com"}):
            self.assertEqual(get_home_widgets(owner)["selected"], ["mesa_control", "pendientes"])

    def test_duplicate_card_is_rejected(self):
        user = profile("user@example.com", {"clientes": "lectura"})
        with self.assertRaises(HTTPException) as error:
            set_home_widgets(HomeWidgetPayload(module_keys=["clientes", "clientes"]), user)
        self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()


class UnifiedHomeTests(unittest.TestCase):
    def setUp(self):
        from database import Base
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)
        self.home_patch = patch('services.home_widgets.SessionLocal', self.Session)
        self.dashboard_patch = patch('services.dashboards.SessionLocal', self.Session)
        self.home_patch.start(); self.dashboard_patch.start()
        self.user = profile('owner@example.com', {'clientes': 'lectura', 'dashboards': 'lectura', 'renovaciones': 'lectura'})

    def tearDown(self):
        self.home_patch.stop(); self.dashboard_patch.stop(); self.engine.dispose()

    def test_migrates_existing_selections_without_changing_dashboard(self):
        from services import home_widgets as home, dashboards
        set_home_widgets(HomeWidgetPayload(module_keys=['clientes']), self.user)
        dashboards.save_layout(dashboards.Layout(widgets=['renewals']), self.user)
        self.assertEqual(home.get_home_layout(self.user)['selected'], ['indicator:renewals', 'clientes'])
        home.set_home_layout(home.HomeLayoutPayload(items=['clientes', 'indicator:renewals']), self.user)
        self.assertEqual(home.get_home_layout(self.user)['selected'], ['clientes', 'indicator:renewals'])
        self.assertEqual(dashboards.preferences(self.user)['selected'], ['renewals'])

    def test_empty_layout_persists_and_other_user_is_independent(self):
        from services import home_widgets as home
        home.set_home_layout(home.HomeLayoutPayload(items=[]), self.user)
        self.assertEqual(home.get_home_layout(self.user)['selected'], [])
        other = profile('other@example.com', {'clientes': 'lectura'})
        self.assertEqual(home.get_home_layout(other)['selected'], ['clientes'])

    def test_permissions_filter_saved_indicators_and_reject_forged_items(self):
        from services import home_widgets as home
        home.set_home_layout(home.HomeLayoutPayload(items=['indicator:renewals', 'clientes']), self.user)
        restricted = profile(self.user.username, {'clientes': 'lectura', 'renovaciones': 'lectura'})
        self.assertEqual(home.get_home_layout(restricted)['selected'], ['clientes'])
        for items in [['indicator:renewals'], ['indicator:loads'], ['not-a-module']]:
            with self.assertRaises(HTTPException) as denied:
                home.set_home_layout(home.HomeLayoutPayload(items=items), restricted)
            self.assertEqual(denied.exception.status_code, 403)
        with self.assertRaises(HTTPException) as duplicate:
            home.set_home_layout(home.HomeLayoutPayload(items=['clientes', 'clientes']), self.user)
        self.assertEqual(duplicate.exception.status_code, 422)

    def test_sizes_persist_with_order_per_user_and_survive_older_clients(self):
        from services import home_widgets as home
        payload = home.HomeLayoutPayload(items=['clientes', 'indicator:renewals'], sizes={'clientes': 'wide', 'indicator:renewals': 'compact'})
        result = home.set_home_layout(payload, self.user)
        self.assertEqual(result['sizes'], payload.sizes)
        self.assertEqual(home.get_home_layout(self.user)['sizes'], payload.sizes)
        home.set_home_layout(home.HomeLayoutPayload(items=['indicator:renewals', 'clientes']), self.user)
        self.assertEqual(home.get_home_layout(self.user)['sizes'], payload.sizes)
        other = profile('other@example.com', {'clientes': 'lectura'})
        self.assertEqual(home.get_home_layout(other)['sizes'], {'clientes': 'compact'})
        restricted = profile(self.user.username, {'clientes': 'lectura'})
        self.assertEqual(home.get_home_layout(restricted)['sizes'], {'clientes': 'wide'})

    def test_invalid_sizes_and_unselected_items_are_rejected(self):
        from services import home_widgets as home
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            home.HomeLayoutPayload(items=['clientes'], sizes={'clientes': 'huge'})
        with self.assertRaises(HTTPException) as error:
            home.set_home_layout(home.HomeLayoutPayload(items=['clientes'], sizes={'indicator:loads': 'wide'}), self.user)
        self.assertEqual(error.exception.status_code, 422)
        home.set_home_layout(home.HomeLayoutPayload(items=[], sizes={}), self.user)
        self.assertEqual(home.get_home_layout(self.user)['sizes'], {})

    def test_corner_dimensions_persist_and_stay_private(self):
        from services import home_widgets as home
        requested = {'clientes': {'columns': 3, 'height': 420}, 'indicator:renewals': {'columns': 2, 'height': 600}}
        result = home.set_home_layout(home.HomeLayoutPayload(items=list(requested), dimensions=requested), self.user)
        self.assertEqual(result['dimensions'], requested)
        self.assertEqual(home.get_home_layout(self.user)['dimensions'], requested)
        # A previous client which omits dimensions must preserve them.
        home.set_home_layout(home.HomeLayoutPayload(items=list(requested), sizes={'clientes': 'wide'}), self.user)
        self.assertEqual(home.get_home_layout(self.user)['dimensions'], requested)
        other = profile('other@example.com', {'clientes': 'lectura'})
        self.assertEqual(home.get_home_layout(other)['dimensions'], {})
        restricted = profile(self.user.username, {'clientes': 'lectura'})
        self.assertEqual(home.get_home_layout(restricted)['dimensions'], {'clientes': requested['clientes']})
        home.set_home_layout(home.HomeLayoutPayload(items=list(requested), dimensions={}), self.user)
        self.assertEqual(home.get_home_layout(self.user)['dimensions'], {})

    def test_corner_dimensions_are_bounded_and_scoped(self):
        from services import home_widgets as home
        from pydantic import ValidationError
        for columns, height in [(0, 300), (5, 300), (2, 207), (2, 1201), (2.5, 400)]:
            with self.assertRaises(ValidationError):
                home.HomeLayoutPayload(items=['clientes'], dimensions={'clientes': {'columns': columns, 'height': height}})
        with self.assertRaises(HTTPException) as denied:
            home.set_home_layout(home.HomeLayoutPayload(items=['clientes'], dimensions={'indicator:loads': {'columns': 2, 'height': 400}}), self.user)
        self.assertEqual(denied.exception.status_code, 422)
