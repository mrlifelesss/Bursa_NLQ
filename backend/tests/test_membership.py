"""Exercise member authorization without calling Cognito or DynamoDB."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt

from backend import member_auth, server


class MembershipTest(unittest.TestCase):
    pool_id = "us-east-1_testpool"
    issuer = f"https://cognito-idp.us-east-1.amazonaws.com/{pool_id}"
    client_id = "testappclient"
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.client = TestClient(server.app)
        env = patch.dict("os.environ", {
            "COGNITO_USER_POOL_ID": self.pool_id,
            "COGNITO_CLIENT_ID": self.client_id,
        })
        env.start()
        self.addCleanup(env.stop)
        signing = patch.object(member_auth, "_key_client")
        key_client = signing.start()
        self.addCleanup(signing.stop)
        key_client.return_value.get_signing_key.return_value = SimpleNamespace(
            key=self.signing_key.public_key(),
        )

    def token(self, **updates):
        claims = {
            "iss": self.issuer,
            "sub": "member-test",
            "client_id": self.client_id,
            "token_use": "access",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
            **updates,
        }
        return jwt.encode(claims, self.signing_key, algorithm="RS256", headers={"kid": "test-key"})

    def test_member_surfaces_require_a_token(self):
        for path in ("/company-suggestions", "/report-suggestions", "/smart-suggestions"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)
        for path in ("/announcements", "/filters"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, json={"query": "reports"}).status_code, 401)
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_valid_access_token(self):
        response = self.client.get("/company-suggestions", headers={"Authorization": f"Bearer {self.token()}"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_signatures_are_verified(self):
        trusted_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        with patch.object(member_auth, "_key_client") as key_client:
            key_client.return_value.get_signing_key.return_value = SimpleNamespace(key=trusted_key.public_key())
            response = self.client.get(
                "/company-suggestions",
                headers={"Authorization": f"Bearer {self.token()}"},
            )
        self.assertEqual(response.status_code, 401)

    def test_incompatible_tokens_are_rejected(self):
        for updates in (
            {"token_use": "id"},
            {"client_id": "different-app"},
            {"iss": "https://example.invalid/another-pool"},
            {"exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
        ):
            with self.subTest(updates=updates):
                response = self.client.get(
                    "/company-suggestions",
                    headers={"Authorization": f"Bearer {self.token(**updates)}"},
                )
                self.assertEqual(response.status_code, 401)

    def test_search_backend_config_and_raw_output_are_server_owned(self):
        parsed = server.QueryParseResult()
        with patch.object(server, "_parse_search", return_value=parsed), patch.object(
            server, "_query_announcements", return_value=[{"reportId": "123", "secret": "test"}],
        ) as query:
            response = self.client.post(
                "/announcements",
                json={"query": "reports", "include_raw": True, "table_name": "ignored", "mode": "partiql"},
                headers={"Authorization": f"Bearer {self.token()}"},
            )
        self.assertEqual(response.status_code, 200)
        query.assert_called_once_with(parsed, 50)
        body = response.json()
        self.assertEqual(body["items"][0]["reportId"], "123")
        self.assertNotIn("secret", body["items"][0])
        self.assertNotIn("rawItems", body)
        self.assertNotIn("renderedPartiql", body)

    def test_gsi_results_with_unprojected_report_ids_are_hydrated_in_order(self):
        cfg = server._announcements_schema()
        first = {"issuerName": "issuer1", "publicationDate": "2026-01-01"}
        second = {"issuerName": "issuer2", "publicationDate": "2026-01-02", "reportId": "second"}
        dynamodb = Mock()
        dynamodb.batch_get_item.return_value = {
            "Responses": {cfg.table_name: [{**first, "reportId": "first"}]},
        }
        result = server._hydrate_index_rows(dynamodb, cfg, [first, second])
        self.assertEqual([row["reportId"] for row in result], ["first", "second"])
        dynamodb.batch_get_item.assert_called_once_with(RequestItems={cfg.table_name: {"Keys": [first]}})

    def test_search_links_to_the_exact_published_report(self):
        rows = [
            {"reportId": "123"},
            {"reportId": "124", "reportUrl": "https://example.com/original.pdf"},
            {"issuerName": "Example"},
        ]
        with patch.object(server, "_parse_search", return_value=server.QueryParseResult()), patch.object(
            server, "_query_announcements", return_value=rows,
        ), patch.object(server, "portfolio_links", return_value={"123": "/reports/t049/H123"}):
            response = self.client.post(
                "/announcements", json={"query": "reports"},
                headers={"Authorization": f"Bearer {self.token()}"},
            )
        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        self.assertEqual([item["portfolioUrl"] for item in items], ["/reports/t049/H123", None, None])
