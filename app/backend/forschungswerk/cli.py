"""Kommandozeilen-Helfer für den Installer.

Aufrufe:
    python -m forschungswerk.cli init-admin --username admin --password '…'
    python -m forschungswerk.cli set-password --username admin --password '…'
    python -m forschungswerk.cli status
"""
from __future__ import annotations

import argparse
import os
import sys

from . import APP_NAME, VERSION, config, db, store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="forschungswerk")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init-admin", help="Admin anlegen, falls noch kein Nutzer existiert")
    p_init.add_argument("--username", default="admin")
    p_init.add_argument("--password", default=os.getenv("FW_ADMIN_PASSWORD", ""))
    p_set = sub.add_parser("set-password", help="Passwort eines Nutzers setzen")
    p_set.add_argument("--username", default="admin")
    p_set.add_argument("--password", default=os.getenv("FW_ADMIN_PASSWORD", ""))
    sub.add_parser("status", help="Kurzstatus ausgeben")

    args = parser.parse_args(argv)
    db.init_db()

    if args.command == "init-admin":
        if not args.password:
            print("Fehler: --password oder FW_ADMIN_PASSWORD erforderlich.", file=sys.stderr)
            return 2
        created = store.ensure_admin(args.username, args.password)
        print("Admin angelegt." if created else "Admin existiert bereits – unverändert.")
        return 0
    if args.command == "set-password":
        if not args.password:
            print("Fehler: --password oder FW_ADMIN_PASSWORD erforderlich.", file=sys.stderr)
            return 2
        user = store.get_user_by_username(args.username)
        if not user:
            print(f"Fehler: Nutzer '{args.username}' existiert nicht.", file=sys.stderr)
            return 1
        store.set_user_password(user["id"], args.password)
        print("Passwort aktualisiert.")
        return 0
    if args.command == "status":
        cfg = store.get_secret_settings()
        print(f"{APP_NAME} {VERSION}")
        print(f"Datenverzeichnis: {config.data_dir()}")
        print(f"Nutzer: {store.count_users()}")
        print(f"OpenRouter-Key gesetzt: {'ja' if cfg.get('openrouter_api_key') else 'nein'}")
        print(f"Standardmodell: {cfg.get('default_model') or '-'}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
