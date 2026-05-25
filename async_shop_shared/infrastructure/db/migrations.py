from pathlib import Path
from typing import Any


async def apply_migrations(connection: Any) -> None:
    migration_path = Path(__file__).resolve().parents[3] / "migrations" / "0001_initial.sql"
    await connection.execute(migration_path.read_text(encoding="utf-8"))
