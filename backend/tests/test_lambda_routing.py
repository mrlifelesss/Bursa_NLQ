"""Exercise the Lambda entry point with API Gateway event fixtures."""

import asyncio
import json
import unittest

from backend.server import _without_api_stage, handler


NATIVE_DOMAIN = "exampleapi.execute-api.us-east-1.amazonaws.com"


def http_event(path, *, stage="prod", domain=NATIVE_DOMAIN):
    return {
        "version": "2.0",
        "rawPath": path,
        "rawQueryString": "",
        "headers": {"host": domain},
        "requestContext": {
            "domainName": domain,
            "stage": stage,
            "http": {"path": path, "method": "GET", "sourceIp": "192.0.2.1"},
        },
    }


class LambdaRoutingTest(unittest.TestCase):
    def invoke(self, event):
        with asyncio.Runner():
            return handler(event, None)

    def test_native_named_stage_reaches_health(self):
        for stage in ("prod", "staging"):
            with self.subTest(stage=stage):
                event = http_event(f"/{stage}/health", stage=stage)
                response = self.invoke(event)
                self.assertEqual(response["statusCode"], 200)
                self.assertEqual(json.loads(response["body"]), {"ok": True})
                self.assertEqual(event["requestContext"]["http"]["path"], f"/{stage}/health")

    def test_prefixless_paths_keep_their_routes(self):
        for stage, domain in (
            ("prod", NATIVE_DOMAIN),
            ("$default", NATIVE_DOMAIN),
            ("prod", "bursa.example.com"),
        ):
            with self.subTest(stage=stage, domain=domain):
                self.assertEqual(self.invoke(http_event("/health", stage=stage, domain=domain))["statusCode"], 200)

    def test_strips_only_exact_named_stage_on_native_domain(self):
        for path, stage, domain in (
            ("/production/health", "prod", NATIVE_DOMAIN),
            ("/prod/health", "$default", NATIVE_DOMAIN),
            ("/prod/health", "prod", "bursa.example.com"),
        ):
            with self.subTest(path=path, stage=stage, domain=domain):
                event = http_event(path, stage=stage, domain=domain)
                self.assertIs(_without_api_stage(event), event)

    def test_preserves_v1_and_events_without_http_context(self):
        for event in (
            {"version": "1.0", "path": "/prod/health", "requestContext": {"stage": "prod"}},
            {"version": "2.0", "requestContext": {"domainName": NATIVE_DOMAIN, "stage": "prod"}},
            {"version": "2.0"},
            {},
        ):
            with self.subTest(event=event):
                self.assertIs(_without_api_stage(event), event)

    def test_member_route_remains_guarded_after_normalization(self):
        response = self.invoke(http_event("/prod/company-suggestions"))
        self.assertEqual(response["statusCode"], 401)
        self.assertEqual(response["headers"]["www-authenticate"], "Bearer")
