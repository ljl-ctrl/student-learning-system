"""Environment loading shared by the API and command-line entry points."""

import os
from pathlib import Path

from dotenv import load_dotenv


def load_environment() -> None:
    """Load backend/.env in a source checkout, preserving exported variables.

    Installed distributions read .env in the working directory. LEARNING_ENV_FILE
    can select another file, and LEARNING_DEMO_SKIP_DOTENV=1 disables file loading.
    """
    if os.environ.get("LEARNING_DEMO_SKIP_DOTENV") == "1":
        return
    backend_directory = Path(__file__).resolve().parents[3]
    default_file = (
        backend_directory / ".env"
        if (backend_directory / "pyproject.toml").is_file()
        else Path.cwd() / ".env"
    )
    env_file = Path(os.environ.get("LEARNING_ENV_FILE", str(default_file)))
    load_dotenv(env_file, override=False)


load_environment()
