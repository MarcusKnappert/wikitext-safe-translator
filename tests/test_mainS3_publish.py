import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pywikibot

import mainS3_publish


class IgnoreListTests(unittest.TestCase):
    def test_appends_publish_entry_in_existing_format(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ignore_list = Path(directory) / "ignore_list.txt"

            added = mainS3_publish.append_ignore_list_entry(
                "German article",
                ignore_list,
                today=date(2026, 12, 30),
            )

            self.assertTrue(added)
            self.assertEqual(
                ignore_list.read_text(encoding="utf-8"),
                "German article | 2026-12-30 | Translated already.\n",
            )

    def test_does_not_duplicate_existing_title(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ignore_list = Path(directory) / "ignore_list.txt"
            original = "German article | 2026-12-18 | Translated already.\n"
            ignore_list.write_text(original, encoding="utf-8")

            added = mainS3_publish.append_ignore_list_entry(
                "German article",
                ignore_list,
                today=date(2026, 12, 30),
            )

            self.assertFalse(added)
            self.assertEqual(ignore_list.read_text(encoding="utf-8"), original)


class WikidataSitelinkTests(unittest.TestCase):
    @patch.object(
        mainS3_publish.pywikibot.config,
        "usernames",
        {"wikipedia": {"en": "Configured user"}, "wikidata": {}},
    )
    def test_reuses_english_wikipedia_username_for_wikidata(self) -> None:
        mainS3_publish.configure_wikidata_username()

        self.assertEqual(
            mainS3_publish.pywikibot.config.usernames["wikidata"]["wikidata"],
            "Configured user",
        )

    @patch.object(mainS3_publish.pywikibot, "Page")
    @patch.object(mainS3_publish.pywikibot, "Site")
    @patch.object(mainS3_publish.pywikibot.ItemPage, "fromPage")
    def test_adds_sitelink_when_missing(
        self,
        from_page: Mock,
        site_factory: Mock,
        page_factory: Mock,
    ) -> None:
        german_site = Mock()
        english_site = Mock()
        site_factory.side_effect = [german_site, english_site]
        german_page = Mock()
        english_page = Mock()
        page_factory.side_effect = [german_page, english_page]
        item = Mock()
        item.getSitelink.side_effect = pywikibot.exceptions.NoSiteLinkError(
            item, "enwiki"
        )
        from_page.return_value = item

        updated = mainS3_publish.add_wikidata_sitelink(
            "German article", "English article"
        )

        self.assertTrue(updated)
        item.site.login.assert_called_once_with()
        item.setSitelink.assert_called_once_with(
            english_page,
            summary="Adding English Wikipedia sitelink for German article",
        )

    @patch.object(mainS3_publish.pywikibot, "Page")
    @patch.object(mainS3_publish.pywikibot, "Site")
    @patch.object(mainS3_publish.pywikibot.ItemPage, "fromPage")
    def test_preserves_existing_english_sitelink(
        self,
        from_page: Mock,
        site_factory: Mock,
        page_factory: Mock,
    ) -> None:
        site_factory.side_effect = [Mock(), Mock()]
        page_factory.return_value = Mock()
        item = Mock()
        item.getSitelink.return_value = "Existing English article"
        from_page.return_value = item

        with self.assertLogs(level="WARNING"):
            updated = mainS3_publish.add_wikidata_sitelink(
                "German article", "New English article"
            )

        self.assertFalse(updated)
        item.site.login.assert_not_called()
        item.setSitelink.assert_not_called()

    @patch.object(mainS3_publish.pywikibot, "Page")
    @patch.object(mainS3_publish.pywikibot, "Site")
    @patch.object(mainS3_publish.pywikibot.ItemPage, "fromPage")
    def test_treats_matching_existing_sitelink_as_success(
        self,
        from_page: Mock,
        site_factory: Mock,
        page_factory: Mock,
    ) -> None:
        site_factory.side_effect = [Mock(), Mock()]
        page_factory.return_value = Mock()
        item = Mock()
        item.getSitelink.return_value = "English article"
        from_page.return_value = item

        updated = mainS3_publish.add_wikidata_sitelink(
            "German article", "English article"
        )

        self.assertTrue(updated)
        item.setSitelink.assert_not_called()


class PublishSideEffectTests(unittest.TestCase):
    @patch.object(mainS3_publish, "add_wikidata_sitelink")
    @patch.object(mainS3_publish.pywikibot, "Page")
    @patch.object(mainS3_publish.pywikibot, "Site")
    def test_records_publication_even_if_wikidata_edit_fails(
        self,
        site_factory: Mock,
        page_factory: Mock,
        add_sitelink: Mock,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            temp_dir = root / "temp_data"
            temp_dir.mkdir()
            ignore_list = root / "article_search" / "ignore_list.txt"
            ignore_list.parent.mkdir()
            title = "German article"
            (temp_dir / f"{title}.json").write_text(
                json.dumps(
                    {
                        "_metadata": {
                            "german_title": title,
                            "target_en_title": "English article",
                        }
                    }
                ),
                encoding="utf-8",
            )
            (temp_dir / f"Artikel {title}.txt").write_text(
                "Published text", encoding="utf-8"
            )

            site = Mock()
            site_factory.return_value = site
            page = Mock()
            page.exists.return_value = False
            talk_page = Mock()
            talk_page.exists.return_value = False
            page.toggleTalkPage.return_value = talk_page
            page_factory.return_value = page
            add_sitelink.side_effect = pywikibot.exceptions.Error(
                "Wikidata unavailable"
            )

            with (
                patch.object(mainS3_publish, "__file__", str(root / "mainS3_publish.py")),
                patch.object(mainS3_publish, "IGNORE_LIST_FILE", ignore_list),
                self.assertLogs(level="ERROR") as logs,
            ):
                mainS3_publish.publish_article(title)

            self.assertEqual(
                ignore_list.read_text(encoding="utf-8"),
                "German article | "
                f"{date.today().isoformat()} | Translated already.\n",
            )
            page.save.assert_called_once()
            talk_page.save.assert_called_once()
            self.assertIn("Wikidata unavailable", logs.output[0])

    @patch.object(mainS3_publish, "add_wikidata_sitelink", return_value=True)
    @patch.object(mainS3_publish.pywikibot, "Page")
    @patch.object(mainS3_publish.pywikibot, "Site")
    def test_existing_english_article_is_linked_without_republishing(
        self,
        site_factory: Mock,
        page_factory: Mock,
        add_sitelink: Mock,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            temp_dir = root / "temp_data"
            temp_dir.mkdir()
            ignore_list = root / "article_search" / "ignore_list.txt"
            ignore_list.parent.mkdir()
            title = "German article"
            (temp_dir / f"{title}.json").write_text(
                json.dumps(
                    {
                        "_metadata": {
                            "german_title": title,
                            "target_en_title": "English article",
                        }
                    }
                ),
                encoding="utf-8",
            )
            (temp_dir / f"Artikel {title}.txt").write_text(
                "Translated text", encoding="utf-8"
            )

            site_factory.return_value = Mock()
            page = Mock()
            page.exists.return_value = True
            page_factory.return_value = page

            with (
                patch.object(mainS3_publish, "__file__", str(root / "mainS3_publish.py")),
                patch.object(mainS3_publish, "IGNORE_LIST_FILE", ignore_list),
            ):
                mainS3_publish.publish_article(title)

            add_sitelink.assert_called_once_with(title, "English article")
            page.save.assert_not_called()
            self.assertEqual(
                ignore_list.read_text(encoding="utf-8"),
                "German article | "
                f"{date.today().isoformat()} | Translated already.\n",
            )

    @patch.object(
        mainS3_publish,
        "add_wikidata_sitelink",
        side_effect=pywikibot.exceptions.MaxlagTimeoutError("maxlag"),
    )
    @patch.object(mainS3_publish.pywikibot, "Page")
    @patch.object(mainS3_publish.pywikibot, "Site")
    def test_existing_article_maxlag_error_explains_retry(
        self,
        site_factory: Mock,
        page_factory: Mock,
        add_sitelink: Mock,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            temp_dir = root / "temp_data"
            temp_dir.mkdir()
            title = "German article"
            (temp_dir / f"{title}.json").write_text(
                json.dumps(
                    {
                        "_metadata": {
                            "german_title": title,
                            "target_en_title": "English article",
                        }
                    }
                ),
                encoding="utf-8",
            )
            (temp_dir / f"Artikel {title}.txt").write_text(
                "Translated text", encoding="utf-8"
            )

            site_factory.return_value = Mock()
            page = Mock()
            page.exists.return_value = True
            page_factory.return_value = page

            with (
                patch.object(mainS3_publish, "__file__", str(root / "mainS3_publish.py")),
                self.assertLogs(level="ERROR") as logs,
            ):
                mainS3_publish.publish_article(title)

            self.assertIn("temporary server/replica lag", logs.output[0])
            self.assertIn("maxlag safeguard", logs.output[0])
            self.assertIn("retry later", logs.output[0])
            self.assertIn("not an account-permission error", logs.output[0])


if __name__ == "__main__":
    unittest.main()
