import unittest
import copy
from unittest.mock import patch

import server


class ConfigurationTests(unittest.TestCase):

    # Start each test with a copy of our normal configuration.
    def setUp(self):
        self.config = {
            "auth": copy.deepcopy(server.CONFIG["auth"]),
            "reports": {
                "unpaid_expiry_seconds": 60
            },
            "uploads": {
                "max_size_mb": 5
            },
            "diagnostics": {
                "critical_threshold": 70,
                "warning_threshold": 30,
                "critical_score_deduction": 20,
                "warning_score_deduction": 10
            },
            "server": {
                "host": "127.0.0.1",
                "port": 8000
            },
            "email": {
                "sender_name": "Database Paywall Demo",
                "timeout_seconds": 10,
                "max_attempts": 3,
                "retry_delays_seconds": [2, 5],
                "max_retry_delay_seconds": 60,
                "event_days": 30
            }
        }

    # A normal configuration should pass.
    def test_valid_configuration(self):
        server.validate_config(self.config)

    # Missing configuration sections should be rejected.
    def test_missing_section(self):
        config = copy.deepcopy(self.config)
        del config["reports"]

        with self.assertRaises(RuntimeError):
            server.validate_config(config)

    # Expiration cannot be zero.
    def test_invalid_expiration(self):
        config = copy.deepcopy(self.config)
        config["reports"]["unpaid_expiry_seconds"] = 0

        with self.assertRaises(RuntimeError):
            server.validate_config(config)

    # Upload size must be positive.
    def test_invalid_upload_size(self):
        config = copy.deepcopy(self.config)
        config["uploads"]["max_size_mb"] = 0

        with self.assertRaises(RuntimeError):
            server.validate_config(config)

    # Diagnostic thresholds must be within 0-100.
    def test_invalid_threshold(self):
        config = copy.deepcopy(self.config)
        config["diagnostics"]["critical_threshold"] = 110

        with self.assertRaises(RuntimeError):
            server.validate_config(config)

    # Critical threshold must exceed warning threshold.
    def test_invalid_threshold_relationship(self):
        config = copy.deepcopy(self.config)
        config["diagnostics"]["critical_threshold"] = 30
        config["diagnostics"]["warning_threshold"] = 40

        with self.assertRaises(RuntimeError):
            server.validate_config(config)

    # Server port must be within the allowed range.
    def test_invalid_server_port(self):
        config = copy.deepcopy(self.config)
        config["server"]["port"] = 99999

        with self.assertRaises(RuntimeError):
            server.validate_config(config)

    # Server host cannot be empty.
    def test_invalid_server_host(self):
        config = copy.deepcopy(self.config)
        config["server"]["host"] = ""

        with self.assertRaises(RuntimeError):
            server.validate_config(config)

    def test_network_binding_rejected(self):
        self.config["server"]["host"] = "0.0.0.0"
        with self.assertRaises(RuntimeError):
            server.validate_config(self.config)

    # Missing individual settings should be rejected.
    def test_missing_individual_setting(self):
        config = copy.deepcopy(self.config)
        del config["reports"]["unpaid_expiry_seconds"]

        with self.assertRaisesRegex(RuntimeError, "Missing setting"):
            server.validate_config(config)

    # Numeric settings should not accept strings.
    def test_invalid_setting_type(self):
        config = copy.deepcopy(self.config)
        config["reports"]["unpaid_expiry_seconds"] = "60"

        with self.assertRaises(RuntimeError):
            server.validate_config(config)
    
    # Optional environment variables can be missing.
    def test_optional_environment_variable(self):
        with patch("server.os.getenv", return_value=None):
            result = server.get_env_variable("STRIPE_SECRET_KEY")

        self.assertIsNone(result)

    # Required environment variables must exist.
    def test_missing_required_environment_variable(self):
        with patch("server.os.getenv", return_value=None):
            with self.assertRaises(RuntimeError):
                server.get_env_variable("DATABASE_URL", required=True)

    # Existing environment variables should return their values.
    def test_existing_environment_variable(self):
        with patch(
            "server.os.getenv",
            return_value="example"
        ):
            result = server.get_env_variable("APP_SECRET_KEY")

        self.assertEqual(result, "example")

if __name__ == "__main__":
    unittest.main()
