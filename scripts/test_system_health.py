import unittest
from system_health import log_stats, notify


class HealthTests(unittest.TestCase):
    def test_rate_limit_and_recovery(self):
        messages = []
        first = notify(["disk"], {}, 10000, messages.append)
        self.assertEqual(notify(["disk"], first, 10500, messages.append), first)
        self.assertEqual(notify([], first, 10100, messages.append), first)
        recovered = notify([], first, 10600, messages.append)
        self.assertEqual(len(messages), 2)
        self.assertIn("recovered disk", messages[-1])
        self.assertEqual(notify([], recovered, 20000, messages.append), recovered)

    def test_log_projection(self):
        stats = log_stats(['{"event":"http_request","status":503,"token":"private",'
                           '"request_id":"abc","duration_ms":42}', "invalid"], "abc")
        self.assertEqual(stats["http_5xx"], 1)
        self.assertEqual(stats["max_ms"], 42)
        self.assertNotIn("private", str(stats))
        self.assertEqual(len(stats["matches"]), 1)


if __name__ == "__main__":
    unittest.main()
