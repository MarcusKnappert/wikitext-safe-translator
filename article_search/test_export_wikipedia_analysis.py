import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

from article_search import export_wikipedia_analysis


class ReadRowsIgnoreListTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        directory = Path(self.temp_dir.name)
        self.database_file = directory / "wikipedia_articles.db"
        self.ignore_list_file = directory / "ignore_list.txt"
        self.database_patcher = patch.object(
            export_wikipedia_analysis, "DATABASE_FILE", self.database_file
        )
        self.ignore_list_patcher = patch.object(
            export_wikipedia_analysis, "IGNORE_LIST_FILE", self.ignore_list_file
        )
        self.database_patcher.start()
        self.ignore_list_patcher.start()
        self.addCleanup(self.database_patcher.stop)
        self.addCleanup(self.ignore_list_patcher.stop)
        self.addCleanup(self.temp_dir.cleanup)

        with sqlite3.connect(self.database_file) as connection:
            connection.execute(
                """
                CREATE TABLE articles (
                    german_title TEXT,
                    english_title TEXT,
                    german_text TEXT,
                    english_text TEXT,
                    german_pageviews_30d INTEGER,
                    german_pageviews_unavailable_days INTEGER,
                    german_pageviews_start_date TEXT,
                    german_pageviews_end_date TEXT,
                    english_pageviews_30d INTEGER,
                    english_pageviews_unavailable_days INTEGER,
                    english_pageviews_start_date TEXT,
                    english_pageviews_end_date TEXT
                )
                """
            )
            connection.executemany(
                "INSERT INTO articles (german_title) VALUES (?)",
                [
                    ("Recent",),
                    ("On cutoff",),
                    ("Old",),
                    ("Invalid date",),
                    ("Missing date",),
                    ("recent",),
                ],
            )

    def test_filters_only_recent_titles_and_trims_pipe_fields(self) -> None:
        self.ignore_list_file.write_text(
            "  Recent  | 2024-12-18 | explanatory note\n"
            "On cutoff | 2023-12-17\n"
            "Old | 2023-12-16\n"
            "Invalid date | not-a-date\n"
            "Missing date |   \n",
            encoding="utf-8",
        )

        with self.assertLogs(level="WARNING") as logs:
            rows = export_wikipedia_analysis.read_rows(today=date(2026, 12, 17))

        titles = {row[0] for row in rows}
        self.assertNotIn("Recent", titles)
        self.assertIn("recent", titles)
        self.assertIn("On cutoff", titles)
        self.assertIn("Old", titles)
        self.assertIn("Invalid date", titles)
        self.assertIn("Missing date", titles)
        self.assertEqual(len(logs.output), 2)

        output_file = Path(self.temp_dir.name) / "comparison.xlsx"
        with patch.object(export_wikipedia_analysis, "OUTPUT_FILE", output_file):
            export_wikipedia_analysis.write_workbook(rows)

        with zipfile.ZipFile(output_file) as workbook:
            sheet_xml = workbook.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertNotIn(">Recent<", sheet_xml)
        self.assertIn(">On cutoff<", sheet_xml)

    def test_missing_ignore_list_logs_info_and_keeps_all_rows(self) -> None:
        with self.assertLogs(level="INFO") as logs:
            rows = export_wikipedia_analysis.read_rows(today=date(2026, 12, 17))

        self.assertEqual(len(rows), 6)
        self.assertIn("Ignore list not found", logs.output[0])


if __name__ == "__main__":
    unittest.main()
