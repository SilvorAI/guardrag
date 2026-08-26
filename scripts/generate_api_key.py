"""Genera una API key y devuelve la entrada lista para APP_API_KEYS.

Uso:
    python scripts/generate_api_key.py --id demo-reader --scopes ask:read
    python scripts/generate_api_key.py --id ops --scopes ask:read index:read index:write
"""

from __future__ import annotations

import argparse
import json

from app.security.auth import generate_key, hash_key


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera una API key para GuardRAG.")
    parser.add_argument("--id", required=True, help="Identificador de la credencial")
    parser.add_argument("--scopes", nargs="+", default=["ask:read"], help="Scopes a otorgar")
    args = parser.parse_args()

    raw = generate_key()
    record = {"id": args.id, "hash": hash_key(raw), "scopes": args.scopes}

    print("=" * 72)
    print("CLAVE EN CLARO (se muestra una sola vez, guardala en tu gestor de secretos):")
    print(f"  {raw}")
    print()
    print("Agregá este objeto a APP_API_KEYS en tu .env:")
    print(f"  {json.dumps(record, ensure_ascii=False)}")
    print("=" * 72)


if __name__ == "__main__":
    main()
