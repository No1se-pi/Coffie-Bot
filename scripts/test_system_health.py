import unittest
from system_health import log_stats, notify


class HealthTests(unittest.TestCase):
    def test_platform(self):
        stats=log_stats(['{"event":"client_observation","platform":"browser","build":"20261222.2","stage":"ready","flow":"app","elapsed":110}'],None)
        self.assertEqual(stats["platforms"]["browser/20261222.2"]["p95_ms"],110)

    def test_space(self):
        from system_health import storage_alerts
        self.assertEqual(storage_alerts(4096, 20480, 89), [])
        self.assertEqual(len(storage_alerts(900, 20480, 91)), 5)

    def test_rate_limit_and_recovery(self):
        messages = []
        first = notify(["disk"], {}, 10000, messages.append)
        self.assertEqual(notify(["disk"], first, 10500, messages.append), first)
        self.assertEqual(notify([], first, 10100, messages.append), first)
        recovered = notify([], first, 10600, messages.append)
        self.assertEqual(len(messages), 2)
        self.assertIn("recovered disk", messages[-1])
        self.assertEqual(notify([], recovered, 20000, messages.append), recovered)

    def test_scoped_http_failure_metrics_do_not_count_unrelated_conflicts(self):
        stats = log_stats([
            '{"event":"http_request","status":401,"route":"/me/card"}',
            '{"event":"http_request","status":403,"route":"/admin/customer-merge/confirm"}',
            '{"event":"http_request","status":413,"route":"/staff/receipts/media"}',
            '{"event":"http_request","status":409,"error_code":"order_idempotency_conflict"}',
            '{"event":"http_request","status":409,"error_code":"review_finished"}',
            '{"event":"http_request","status":200,"route":"/admin/media"}',
            '{"event":"client_observation","stage":"timeout"}',
        ], None)
        for key in ("auth_errors", "permission_denials", "merge_endpoint_errors",
                    "media_endpoint_errors", "idempotency_conflicts", "frontend_errors"):
            self.assertEqual(stats[key], 1, key)
        self.assertEqual(stats["http_4xx"], 5)

    def test_log_projection(self):
        stats = log_stats(['{"event":"http_request","status":503,"token":"private",'
                           '"request_id":"abc","duration_ms":42}', "invalid"], "abc")
        self.assertEqual(stats["http_5xx"], 1)
        self.assertEqual(stats["max_ms"], 42)
        self.assertNotIn("private", str(stats))
        self.assertEqual(len(stats["matches"]), 1)


if __name__ == "__main__":
    unittest.main()
