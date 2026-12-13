from datetime import date
import unittest
from unittest.mock import patch

from backend import server
from nlq_parser_v5 import parser


class SearchDatesTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"NLQ_TEST_TODAY": "2026-12-13", "NLQ_LLM_IMPL": "legacy"}))

    @staticmethod
    def parse(text, **options):
        return parser.parse_nlq(text, server.company_aliases, server.report_aliases, **options)

    def test_explicit_numeric_dates_and_ranges(self):
        for text, start, end in (
            ("Teva filings on 2026-01-01", date(2026, 1, 1), date(2026, 1, 1)),
            ("Teva filings from 2025-01-01 to 2025-12-31", date(2025, 1, 1), date(2025, 12, 31)),
            ("דיווחי טבע מאז 01/02/2026", date(2026, 2, 1), date(2026, 12, 13)),
            ("Teva filings since 2026-02-01", date(2026, 2, 1), date(2026, 12, 13)),
            ("טבע 29.02.2024", date(2024, 2, 29), date(2024, 2, 29)),
            ("טבע 21-03-26", date(2026, 3, 21), date(2026, 3, 21)),
        ):
            with self.subTest(text=text):
                result = self.parse(text, allow_llm_fallback=False)
                self.assertIsNone(result.error)
                self.assertEqual((result.time_frame.start_date, result.time_frame.end_date), (start, end))
                self.assertIsNone(result.quantity)

    def test_date_components_do_not_become_result_limits(self):
        for text, quantity in (
            ("2026-01-12 dividend announcements from Teva", None),
            ("10 dividend announcements from Teva on 2026-01-12", 10),
            ("Teva 2023-01-01 5 dividend announcements", 5),
            ("Teva 2023-01-01, 5 dividend announcements", 5),
            ("Teva 2023-01-01 - 5 dividend announcements", 5),
            ("Teva dividend announcements in the last 30 days", None),
        ):
            with self.subTest(text=text):
                result = self.parse(text, allow_llm_fallback=False)
                self.assertIsNone(result.error)
                self.assertEqual(result.quantity, quantity)
                self.assertEqual(result.companies, ["טבע"])
                self.assertIn("דיבידנד", result.report_types)
        self.assertEqual(result.time_frame.start_date, date(2026, 11, 13))
        self.assertEqual(result.time_frame.end_date, date(2026, 12, 13))

    def test_loose_date_matching_does_not_swallow_a_separate_count(self):
        result = self.parse("Teva 2023-01-01, 5 latest reports", allow_llm_fallback=False)
        self.assertIsNone(result.error)
        self.assertEqual(result.time_frame.start_date, date(2023, 1, 1))
        self.assertEqual(result.time_frame.end_date, date(2023, 1, 1))
        self.assertEqual(result.quantity, 5)

    def test_invalid_date_never_runs_the_filing_query_or_model(self):
        for text in ("Teva filings on 2026-02-31", "Teva 2026-01-012", "דיווחי טבע 29/02/2025"):
            with self.subTest(text=text), patch.object(parser, "_llm_parse_single") as llm, patch.object(
                server, "_query_announcements"
            ) as query:
                response = server.announcements(server.AnnouncementsRequest(query=text))
                self.assertEqual(response["items"], [])
                self.assertIn("Invalid date", response["diagnostics"]["error"])
                self.assertNotIn("startDate", response["filters"])
                query.assert_not_called()
                llm.assert_not_called()

    def test_verified_english_names_and_tickers_match_existing_issuers(self):
        for query, company in (
            ("TEVA", "טבע"),
            ("elbit systems", "אלביט מערכות"),
            ("bank leumi", "לאומי"),
            ("Bank Hapoalim", "פועלים"),
            ("TSEM", "טאואר"),
            ("Azrieli Group", "עזריאלי קבוצה"),
            ("ICL Group", "כיל"),
            ("NICE Systems", "נייס"),
            ("Shufersal", "שופרסל"),
        ):
            with self.subTest(query=query):
                result = self.parse(query, allow_llm_fallback=False)
                self.assertEqual(result.companies, [company])
                self.assertIn(company, result.matched_company_aliases)
        suggestions = server._company_name_suggestions("elbit", 8)
        self.assertIn("אלביט מערכות", [item["canonical"] for item in suggestions])

    def test_model_fallback_keeps_explicit_company_dates_and_quantity(self):
        incorrect = parser.QueryParseResult(
            companies=["לאומי"],
            quantity=20,
            time_frame=parser.TimeFrame(kind="absolute", start_date=date(2001, 1, 1), end_date=date(2001, 1, 31)),
        )
        self.enterContext(patch.dict("os.environ", {"NLQ_ESCALATION": "always"}))
        for text in (
            "Please show Teva 2026-01-01, 5 dividend announcements",
            "Please show 5 latest reports from Teva on 2026-01-01",
        ):
            with self.subTest(text=text):
                with patch.object(parser, "_llm_parse_single", return_value=incorrect) as single:
                    result = self.parse(text)
                    single.assert_called_once()
                with patch.object(parser, "_llm_parse_batch", return_value=[incorrect]) as batch:
                    batched = parser.parse_nlq_batch([text], server.company_aliases, server.report_aliases)[0]
                    batch.assert_called_once()
                for parsed in (result, batched):
                    self.assertEqual(parsed.companies, ["טבע"])
                    self.assertEqual(parsed.quantity, 5)
                    self.assertEqual(parsed.time_frame.start_date, date(2026, 1, 1))
                    self.assertEqual(parsed.time_frame.end_date, date(2026, 1, 1))
