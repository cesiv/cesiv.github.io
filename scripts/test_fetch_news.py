import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fetch_news import (
    Article,
    MyMemoryTranslator,
    article_filename,
    article_from_generated_post,
    deduplicate,
    existing_source_urls,
    parse_feed,
    render_post,
    run,
    slugify,
    split_translation_text,
    strip_html,
    untranslated_source_posts,
)


class FetchNewsTests(unittest.TestCase):
    def test_parse_rss_and_atom(self):
        rss = b"""<rss><channel><item><title>Hello &amp; Code</title><link>https://example.com/a</link><description><![CDATA[<p>Useful <b>story</b></p><script>bad</script>]]></description><dc:creator xmlns:dc="x">Ada</dc:creator></item></channel></rss>"""
        atom = b"""<feed xmlns="urn:x"><entry><title>Atom story</title><link href="https://example.com/b" /><summary>Summary</summary><author><name>Ada</name></author></entry></feed>"""
        self.assertEqual(parse_feed(rss, "feed", "RSS", "科技财经")[0].description, "Useful story")
        atom_article = parse_feed(atom, "feed", "Atom")[0]
        self.assertEqual((atom_article.title, atom_article.url), ("Atom story", "https://example.com/b"))

    def test_deduplicate_urls_and_keep_empty_feed_summary(self):
        first = Article("A", "https://EXAMPLE.com/a#fragment", "", "feed")
        duplicate = Article("A again", "https://example.com/a/", "body", "feed")
        self.assertEqual(deduplicate([first, duplicate]), [first])

    def test_html_cleaning_and_safe_stable_slug(self):
        self.assertEqual(strip_html("<p>Hello&nbsp;<b>world</b></p><script>x</script>"), "Hello world")
        self.assertEqual(slugify("C++: The Future of AI / Tools!"), "c-the-future-of-ai-tools")
        self.assertEqual(slugify("中文标题"), "tech-news")

    def test_front_matter_filename_and_idempotency(self):
        article = Article("Original", "https://example.com/story", "body", "Example", "2026-01-02", "Ada", "科技财经")
        content = render_post(article, dt.date(2026, 1, 2))
        self.assertTrue(content.startswith("---\n"))
        self.assertIn('source_url: "https://example.com/story"', content)
        self.assertIn("自动抓取/原文摘要", content)
        self.assertEqual(article_filename(article, dt.date(2026, 1, 2)), article_filename(article, dt.date(2026, 1, 2)))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "post.md"
            path.write_text(content, encoding="utf-8")
            self.assertIn("https://example.com/story", existing_source_urls(Path(directory)))

    def test_translation_keeps_source_title_and_marks_machine_translation(self):
        article = Article("Original title", "https://example.com/story", "Original summary", "Example")
        content = render_post(article, dt.date(2026, 1, 2), "中文标题", "中文摘要")
        self.assertIn('title: "中文标题"', content)
        self.assertIn('original_title: "Original title"', content)
        self.assertIn("MyMemory 免费机器翻译", content)
        self.assertIn("### 原文标题", content)
        self.assertIn("### 原文摘要", content)

    def test_translation_chunks_fit_utf8_limit(self):
        chunks = split_translation_text("word " + "界" * 300, max_bytes=450)
        self.assertTrue(all(len(chunk.encode("utf-8")) <= 450 for chunk in chunks))

    def test_mymemory_translation_uses_public_endpoint_and_budget(self):
        response_body = json.dumps({
            "responseStatus": 200,
            "quotaFinished": False,
            "responseData": {"translatedText": "你好"},
        }).encode("utf-8")

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def read(self):
                return response_body

        translator = MyMemoryTranslator(char_budget=100)
        with patch("fetch_news.urllib.request.urlopen", return_value=FakeResponse()) as urlopen:
            self.assertEqual(translator.translate("Hello"), "你好")
        self.assertEqual(translator.remaining_chars, 95)
        self.assertIn("api.mymemory.translated.net/get?", urlopen.call_args.args[0].full_url)

    def test_translation_preserves_urls_and_respects_budget(self):
        response_body = json.dumps({
            "responseStatus": 200,
            "quotaFinished": False,
            "responseData": {"translatedText": "查看 MYMEMORYURLTOKEN0END"},
        }).encode("utf-8")

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def read(self):
                return response_body

        translator = MyMemoryTranslator(char_budget=100)
        with patch("fetch_news.urllib.request.urlopen", return_value=FakeResponse()):
            self.assertEqual(translator.translate("Read https://example.com/story"), "查看 https://example.com/story")
        exhausted = MyMemoryTranslator(char_budget=2)
        with patch("fetch_news.urllib.request.urlopen") as urlopen:
            self.assertIsNone(exhausted.translate("Hello"))
        urlopen.assert_not_called()

    def test_translation_quota_failure_falls_back_without_repeating_requests(self):
        response_body = json.dumps({
            "responseStatus": 200,
            "quotaFinished": True,
            "responseDetails": "daily quota reached",
            "responseData": {"translatedText": ""},
        }).encode("utf-8")

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return None

            def read(self):
                return response_body

        translator = MyMemoryTranslator()
        with patch("fetch_news.urllib.request.urlopen", return_value=FakeResponse()) as urlopen:
            self.assertIsNone(translator.translate("First article"))
            self.assertIsNone(translator.translate("Second article"))
        urlopen.assert_called_once()

    def test_existing_untranslated_generated_posts_are_eligible_for_backfill(self):
        article = Article("Old title", "https://example.com/old", "Old summary", "Example")
        with tempfile.TemporaryDirectory() as directory:
            posts_dir = Path(directory)
            old_path = posts_dir / "2026-01-02-old-title.md"
            old_path.write_text(render_post(article, dt.date(2026, 1, 2)), encoding="utf-8")
            self.assertEqual(article_from_generated_post(old_path), article)
            translated_path = posts_dir / "2026-01-03-new-title.md"
            translated_path.write_text(
                render_post(article, dt.date(2026, 1, 3), "新标题", "新摘要"),
                encoding="utf-8",
            )
            eligible = untranslated_source_posts(posts_dir)
        self.assertEqual(eligible, {"https://example.com/old": old_path})

    def test_run_translates_existing_generated_post_without_duplicate(self):
        article = Article("Old title", "https://example.com/old", "Old summary", "Example")
        with tempfile.TemporaryDirectory() as directory:
            posts_dir = Path(directory)
            old_path = posts_dir / "2026-01-02-old-title.md"
            old_path.write_text(render_post(article, dt.date(2026, 1, 2)), encoding="utf-8")
            with patch("fetch_news.fetch_feed", return_value=[article]), patch(
                "fetch_news.MyMemoryTranslator.translate",
                side_effect=["旧标题", "旧摘要"],
            ):
                self.assertEqual(run(posts_dir, ["https://example.com/feed"], 5), 0)
            updated = old_path.read_text(encoding="utf-8")
            post_count = len(list(posts_dir.glob("*.md")))
        self.assertIn('title: "旧标题"', updated)
        self.assertIn("### 中文摘要", updated)
        self.assertEqual(post_count, 1)


if __name__ == "__main__":
    unittest.main()
