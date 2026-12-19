import unittest
from unittest.mock import patch, MagicMock

import database


class DatabaseConnectionTests(unittest.TestCase):

    # Missing database credentials should produce a clear error.
    def test_missing_database_url(self):

        with patch("database.os.getenv", return_value=None):

            with self.assertRaisesRegex(
                RuntimeError,
                "DATABASE_URL"
            ):
                database.get_connection()

    # A valid database URL should establish a connection.
    def test_successful_database_connection(self):

        mock_connection = MagicMock()
        mock_connection.execute.return_value.fetchone.side_effect = [
            dict(db="paywall_demo", actor="paywall_app", login="paywall_app",
                 address="127.0.0.1", port=5432),
            {"name": "public"},
        ]

        with patch(
            "database.os.getenv",
            return_value="dbname=paywall_demo user=paywall_app host=localhost"
        ):
            with patch(
                "database.psycopg.connect",
                return_value=mock_connection
            ) as mock_connect:

                result = database.get_connection()

        mock_connect.assert_called_once_with(
            dbname="paywall_demo", user="paywall_app", host="localhost",
            hostaddr="127.0.0.1", port="5432", connect_timeout=5,
            options="-c timezone=UTC", row_factory=database.dict_row
        )
        self.assertIs(result, mock_connection)


if __name__ == "__main__":
    unittest.main()
