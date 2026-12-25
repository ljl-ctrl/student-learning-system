"""Exercise resource loading, module imports and the public API after relocation."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from importlib.resources import files
from pathlib import Path

from tests.support.paths import CONTRACT_DIRECTORY


class TestPackage(unittest.TestCase):
    def test_mysql_triggers_are_available_as_a_package_resource(self):
        schema = (
            files("student_learning_system.resources")
            .joinpath("mysql_triggers.sql")
            .read_text(encoding="utf-8")
        )
        self.assertIn("CREATE TRIGGER", schema)
        self.assertIn("baseline is immutable", schema)

    def test_imports_and_api_contract_outside_repository(self):
        environment = dict(
            os.environ,
            LEARNING_DEMO_SKIP_DOTENV="1",
            MYSQL_USER="contract_check",
            MYSQL_DATABASE="contract_check",
            LLM_API_KEY="",
        )
        script = """
import importlib
import json
import pkgutil
import student_learning_system
for module in pkgutil.walk_packages(student_learning_system.__path__, student_learning_system.__name__ + '.'):
    importlib.import_module(module.name)
from student_learning_system.main import app
from fastapi.testclient import TestClient
with TestClient(app) as client:
    response = client.get('/api/v1/me')
    assert response.status_code == 200, response.text
    assert response.json()['role'] == 'homeroom'
    assert client.get('/api/v1/me', headers={'X-Demo-Role': 'invalid'}).status_code == 422
print(json.dumps(app.openapi(), ensure_ascii=True))
"""
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=directory,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = json.loads((CONTRACT_DIRECTORY / "openapi.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads(result.stdout), expected)

    def test_environment_file_and_exported_values(self):
        script = """
import os
from student_learning_system.config import load_environment
load_environment()
assert os.environ['LEARNING_CONFIG_TEST_FILE'] == 'loaded'
assert os.environ['LEARNING_CONFIG_TEST_OVERRIDE'] == 'exported'
"""
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "settings.env"
            env_file.write_text(
                "LEARNING_CONFIG_TEST_FILE=loaded\nLEARNING_CONFIG_TEST_OVERRIDE=file\n",
                encoding="utf-8",
            )
            environment = dict(
                os.environ,
                LEARNING_ENV_FILE=str(env_file),
                LEARNING_CONFIG_TEST_OVERRIDE="exported",
            )
            environment.pop("LEARNING_DEMO_SKIP_DOTENV", None)
            environment.pop("LEARNING_CONFIG_TEST_FILE", None)
            subprocess.run(
                [sys.executable, "-c", script],
                cwd=directory,
                env=environment,
                capture_output=True,
                text=True,
                check=True,
            )
