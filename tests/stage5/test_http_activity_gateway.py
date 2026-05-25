import inspect
import unittest

from services.workflow_worker.app.application import activities


class HttpActivityGatewayTests(unittest.TestCase):
    def test_temporal_activities_delegate_to_http_clients_not_databases(self):
        source = inspect.getsource(activities)

        self.assertIn("_http_json", source)
        for forbidden in [
            "asyncpg",
            "inventory_mock.",
            "payment_mock.",
            "logistics_mock.",
            "POSTGRES_",
        ]:
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
