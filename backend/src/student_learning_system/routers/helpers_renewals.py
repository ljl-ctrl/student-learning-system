# Domain-specific route helpers.
# ruff: noqa: F401,F403,F405
from .deps import *  # noqa: F403


def package_view(row):
    return Package(
        balance=row["remaining_lessons"],
        **{key: row[key] for key in Package.model_fields if key != "balance"},
    )
