from pathlib import Path
import unittest


class LocalE2EScriptTests(unittest.TestCase):
    def test_script_documents_local_e2e_commands(self):
        project_root = Path(__file__).resolve().parents[2]
        script = project_root / "scripts" / "run-e2e-local.sh"

        contents = script.read_text(encoding="utf-8")

        self.assertIn("docker compose", contents)
        self.assertIn("python -m unittest discover -s tests", contents)
        self.assertIn("tests/e2e", contents)


if __name__ == "__main__":
    unittest.main()
