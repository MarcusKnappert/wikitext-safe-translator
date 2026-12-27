import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import mainS2_finalize
from core import wiki_api_handler


class RenderWikitextTests(unittest.TestCase):
    @patch.object(wiki_api_handler.requests, "post")
    def test_posts_wikitext_and_returns_rendered_html(self, post: Mock) -> None:
        response = Mock()
        response.json.return_value = {"parse": {"text": "<p>Rendered</p>"}}
        post.return_value = response

        html = wiki_api_handler.render_wikitext("Example article", "Article text")

        self.assertEqual(html, "<p>Rendered</p>")
        response.raise_for_status.assert_called_once_with()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://en.wikipedia.org/w/api.php")
        self.assertEqual(
            kwargs["data"],
            {
                "action": "parse",
                "text": "Article text",
                "title": "Example article",
                "contentmodel": "wikitext",
                "prop": "text|categories|links|templates|externallinks",
                "format": "json",
                "formatversion": 2,
            },
        )
        self.assertEqual(kwargs["headers"]["User-Agent"], wiki_api_handler.USER_AGENT)
        self.assertEqual(kwargs["timeout"], 30)

    @patch.object(wiki_api_handler.requests, "post")
    def test_raises_on_mediawiki_api_error(self, post: Mock) -> None:
        response = Mock()
        response.json.return_value = {
            "error": {"code": "badtitle", "info": "Invalid title"}
        }
        post.return_value = response

        with self.assertRaisesRegex(RuntimeError, "Invalid title"):
            wiki_api_handler.render_wikitext("Example article", "Article text")

    @patch.object(wiki_api_handler.requests, "post")
    def test_rejects_response_without_rendered_html(self, post: Mock) -> None:
        response = Mock()
        response.json.return_value = {"parse": {"text": None}}
        post.return_value = response

        with self.assertRaisesRegex(ValueError, "rendered HTML"):
            wiki_api_handler.render_wikitext("Example article", "Article text")

    @patch.object(mainS2_finalize, "render_wikitext", return_value="<p>Rendered</p>")
    def test_finalize_saves_html_from_restored_wikitext(self, render: Mock) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temp_dir = Path(directory)
            title = "Test article"
            (temp_dir / f"{title}.json").write_text(
                json.dumps(
                    {
                        "_metadata": {"german_title": title},
                        "PROTECTED": "{{lang|en|example}}",
                    }
                ),
                encoding="utf-8",
            )
            (temp_dir / f"output 1 translation with placeholders_{title}_LLM.txt").write_text(
                "'''English test'''\nPROTECTED",
                encoding="utf-8",
            )

            mainS2_finalize.finalize_article(title, temp_dir)

            finalized_text = (temp_dir / f"Artikel {title}.txt").read_text(
                encoding="utf-8"
            )
            rendered_html = (temp_dir / f"Artikel {title}.html").read_text(
                encoding="utf-8"
            )

        self.assertIn("{{lang|en|example}}", finalized_text)
        self.assertEqual(rendered_html, "<p>Rendered</p>")
        render.assert_called_once_with("English test", finalized_text)

    @patch.object(
        mainS2_finalize,
        "render_wikitext",
        side_effect=wiki_api_handler.requests.ConnectionError("API unavailable"),
    )
    def test_render_failure_keeps_finalized_wikitext(self, render: Mock) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temp_dir = Path(directory)
            title = "Test article"
            (temp_dir / f"{title}.json").write_text(
                json.dumps({"_metadata": {"german_title": title}}),
                encoding="utf-8",
            )
            (temp_dir / f"output 1 translation with placeholders_{title}_LLM.txt").write_text(
                "'''English test'''",
                encoding="utf-8",
            )

            with self.assertLogs(level="ERROR") as logs:
                mainS2_finalize.finalize_article(title, temp_dir)

            self.assertTrue((temp_dir / f"Artikel {title}.txt").exists())
            self.assertFalse((temp_dir / f"Artikel {title}.html").exists())

        self.assertIn("API unavailable", logs.output[0])
        render.assert_called_once()

    def test_cleanup_removes_old_html_preview(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temp_dir = Path(directory)
            title = "Test article"
            (temp_dir / f"{title}.json").write_text(
                json.dumps(
                    {
                        "_metadata": {
                            "german_title": title,
                            "created_at": "2000-01-01T00:00:00",
                        }
                    }
                ),
                encoding="utf-8",
            )
            html_path = temp_dir / f"Artikel {title}.html"
            html_path.write_text("<p>Old preview</p>", encoding="utf-8")

            mainS2_finalize.cleanup_old_temp_files(temp_dir)

            self.assertFalse(html_path.exists())


if __name__ == "__main__":
    unittest.main()
