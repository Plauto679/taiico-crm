"""One-time, insert-only import from the backend environment."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database import PortalAccount, SessionLocal
from services.portal_store import CATALOG, save, unpack

PREFIXES = {
    "metlife": "METLIFE_AGENT_PORTAL",
    "metlife-old": "METLIFE_OLD_PORTAL",
    "metlife-quote": "METLIFE_QUOTATION_PORTAL",
    "sura": "SURA_PORTAL",
}


def run():
    with SessionLocal.begin() as db:
        for key, prefix in PREFIXES.items():
            row = db.get(PortalAccount, key)
            if row:
                unpack(row)
                print(key, "ya existe")
                continue
            user = os.getenv(prefix + "_USERNAME")
            password = os.getenv(prefix + "_PASSWORD")
            if not user or not password:
                print(key, "sin datos completos")
                continue
            name, agents = CATALOG[key]
            save(db, key, name, user, password, "", agents, 0)
            data = unpack(db.get(PortalAccount, key))
            if (data["username"], data["password"]) != (user, password):
                raise RuntimeError("Falló la verificación de importación.")
            print(key, "verificado")


if __name__ == "__main__":
    run()
