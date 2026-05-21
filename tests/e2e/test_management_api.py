import unittest

from tests.support.api_client import build_management_api_client


class ManagementApiE2ETests(unittest.TestCase):
    def test_health_endpoint_reports_environment(self):
        client = build_management_api_client(app_env="e2e")

        response = client.get("/health")

        self.assertEqual(200, response.status_code)
        self.assertEqual({"status": "ok", "env": "e2e"}, response.json())


if __name__ == "__main__":
    unittest.main()
