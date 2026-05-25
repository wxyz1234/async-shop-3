import importlib
import pathlib
import unittest

from async_shop_shared.config import AppSettings
from async_shop_shared.service_registry import expected_services


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


class ProjectSkeletonTests(unittest.TestCase):
    def test_uv_project_declares_python_314_and_service_scripts(self):
        pyproject = (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")

        self.assertIn('requires-python = ">=3.14"', pyproject)
        self.assertIn("[project.scripts]", pyproject)
        for service in expected_services():
            self.assertIn(f"{service.script_name} =", pyproject)

    def test_all_service_entrypoints_are_importable(self):
        for service in expected_services():
            module_name, _, callable_name = service.entrypoint.partition(":")

            module = importlib.import_module(module_name)

            self.assertTrue(hasattr(module, callable_name), service.entrypoint)

    def test_settings_use_project_defaults_and_environment_overrides(self):
        settings = AppSettings.from_mapping(
            {
                "POSTGRES_HOST": "db.local",
                "TEMPORAL_ADDRESS": "temporal.local:7233",
                "WORKER_POOL_SIZE": "8",
            }
        )

        self.assertEqual("db.local", settings.postgres.host)
        self.assertEqual("temporal.local:7233", settings.temporal.address)
        self.assertEqual(8, settings.worker.pool_size)
        self.assertEqual("orders", settings.temporal.order_task_queue)

    def test_docker_compose_defines_runtime_services(self):
        compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")

        for service_name in [
            "postgres",
            "temporal",
            "temporal-ui",
            "management-api",
            "workflow-worker",
            "inventory-mock",
            "payment-mock",
            "logistics-mock",
        ]:
            self.assertIn(f"  {service_name}:", compose)

        self.assertIn("POSTGRES_DB: async_shop", compose)
        self.assertIn("TEMPORAL_ADDRESS: temporal:7233", compose)

    def test_runtime_services_have_standard_service_layouts(self):
        for service_dir in [
            "management_api",
            "workflow_worker",
            "inventory_mock",
            "payment_mock",
            "logistics_mock",
        ]:
            with self.subTest(service_dir=service_dir):
                service_root = PROJECT_ROOT / "services" / service_dir
                dockerfile = service_root / "Dockerfile"

                self.assertTrue(dockerfile.exists(), dockerfile)
                for app_path in [
                    "app/main.py",
                    "app/api",
                    "app/domain",
                    "app/application",
                    "app/infrastructure",
                    "app/config.py",
                ]:
                    self.assertTrue((service_root / app_path).exists(), service_root / app_path)


if __name__ == "__main__":
    unittest.main()
