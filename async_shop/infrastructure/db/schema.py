from pathlib import Path
from typing import Tuple


def expected_schema_names() -> Tuple[str, ...]:
    return (
        "commerce",
        "orders",
        "inventory_mock",
        "payment_mock",
        "logistics_mock",
        "ops",
    )


def migration_paths(project_root: Path) -> list[Path]:
    return [project_root / "migrations" / "0001_initial.sql"]
