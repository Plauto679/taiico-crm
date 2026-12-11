"""Interactively update only the legacy MetLife portal credentials."""
from getpass import getpass
from pathlib import Path
from dotenv import dotenv_values, set_key


def main():
    path = Path(__file__).resolve().parents[1] / "backend" / ".env"
    if not path.is_file():
        raise SystemExit("No existe backend/.env; no se modificó nada.")
    current = dotenv_values(path)
    username = input("Usuario del portal viejo: ").strip()
    password = getpass("Nueva contraseña del portal viejo: ")
    confirmation = getpass("Confirma la contraseña: ")
    if not username or not password or password != confirmation:
        raise SystemExit("Datos vacíos o contraseñas diferentes; no se modificó nada.")
    if any(c in username + password for c in "\r\n\x00"):
        raise SystemExit("Los datos contienen caracteres no válidos; no se modificó nada.")
    set_key(path, "METLIFE_OLD_PORTAL_USERNAME", username)
    set_key(path, "METLIFE_OLD_PORTAL_PASSWORD", password)
    after = dotenv_values(path)
    protected = ("METLIFE_AGENT_PORTAL_USERNAME", "METLIFE_AGENT_PORTAL_PASSWORD",
                 "METLIFE_QUOTATION_PORTAL_USERNAME", "METLIFE_QUOTATION_PORTAL_PASSWORD")
    if any(current.get(k) != after.get(k) for k in protected):
        raise SystemExit("Error: revisar configuración antes de ejecutar automatizaciones.")
    print("Acceso del portal viejo guardado. Portal nuevo y cotizador sin cambios.")
    print("Se utilizará al iniciar la siguiente corrida; las sesiones de Chrome no cambian.")


if __name__ == "__main__":
    main()
