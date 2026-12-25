"""Create the backend environment and install dependencies from pyproject.toml."""

import argparse
import shutil
import subprocess
import sys
import venv
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-only", action="store_true", help="omit development tools")
    arguments = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 or later is required")
    backend_directory = Path(__file__).resolve().parents[1] / "backend"
    environment_directory = backend_directory / ".venv"
    python_path = environment_directory / (
        "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
    )
    if not python_path.is_file():
        venv.EnvBuilder(with_pip=True).create(environment_directory)
    dependency_target = "." if arguments.runtime_only else ".[dev]"
    subprocess.run(
        [str(python_path), "-m", "pip", "install", "-e", dependency_target],
        cwd=backend_directory,
        check=True,
    )
    environment_file = backend_directory / ".env"
    if not environment_file.exists():
        shutil.copyfile(backend_directory / ".env.example", environment_file)
    print(f"Backend Python: {python_path}")
    print("Dependencies installed. Fill in backend/.env before using MySQL.")


if __name__ == "__main__":
    main()
