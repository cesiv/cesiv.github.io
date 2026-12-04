#!/usr/bin/env python3
"""Fetch public RSS/Atom news feeds and write source-preserving Jekyll posts."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Iterable, List, Optional, Sequence


@dataclass(frozen=True)
class FeedConfig:
    url: str
    source: str
    category: str


DEFAULT_FEEDS = (
    FeedConfig("https://hnrss.org/frontpage", "Hacker News", "技术/编程"),
    FeedConfig("https://github.blog/feed/", "GitHub Blog", "技术/编程"),
    FeedConfig("https://www.infoq.com/feed/", "InfoQ", "技术/编程"),
    FeedConfig("https://feeds.feedburner.com/TechCrunch/", "TechCrunch", "科技财经"),
    FeedConfig("https://www.cnbc.com/id/19854910/device/rss/rss.html", "CNBC Technology", "科技财经"),
)
DEFAULT_MAX_ARTICLES = 5
DEFAULT_TIMEOUT = 20
DEFAULT_TRANSLATION_TIMEOUT = 15
MYMEMORY_URL = "https://api.mymemory.translated.net/get"
MYMEMORY_CHAR_BUDGET = 4500
MYMEMORY_MAX_SEGMENT_BYTES = 450
USER_AGENT = "cesiv.github.io public RSS news bot/1.0"


@dataclass(frozen=True)
class Article:
    title: str
    url: str
    description: str
    source: str
    published: str = ""
    author: str = ""
    category: str = "技术/编程"


class _HTMLTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._ignored = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self._ignored += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"} and self._ignored:
            self._ignored -= 1

    def handle_data(self, data: str) -> None:
        if not self._ignored:
            self.parts.append(data)


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def text_content(element: Optional[ET.Element]) -> str:
    return "" if element is None else " ".join(" ".join(element.itertext()).split())


def strip_html(value: str) -> str:
    parser = _HTMLTextParser()
    parser.feed(html.unescape(value or ""))
    parser.close()
    return " ".join(" ".join(parser.parts).split()).strip()


def _field(fields: dict[str, ET.Element], *names: str) -> str:
    for name in names:
        value = text_content(fields.get(name))
        if value:
            return value
    return ""


def _entry_url(entry: ET.Element) -> str:
    links = [child for child in entry if local_name(child.tag) == "link"]
    for link in links:
        if link.attrib.get("rel", "alternate") in {"alternate", ""} and link.attrib.get("href"):
            return link.attrib["href"].strip()
    for link in links:
        value = link.attrib.get("href") or text_content(link)
        if value.strip():
            return value.strip()
    return ""


def parse_feed(
    payload: bytes,
    feed_url: str,
    source: str = "",
    category: str = "技术/编程",
) -> List[Article]:
    """Parse RSS 2.0 or Atom, skipping entries without a usable title/link."""
    root = ET.fromstring(payload)
    entries = [node for node in root.iter() if local_name(node.tag) in {"item", "entry"}]
    articles: List[Article] = []
    for index, entry in enumerate(entries, 1):
        fields = {local_name(child.tag): child for child in entry}
        title = strip_html(_field(fields, "title"))
        url = _entry_url(entry)
        if not title or not url.startswith(("http://", "https://")):
            print(f"Warning: skipped entry {index} in {feed_url}: missing title or HTTP(S) link.", file=sys.stderr)
            continue
        description = strip_html(_field(fields, "description", "summary", "content", "encoded"))
        published = _field(fields, "pubdate", "published", "updated", "date")
        author = strip_html(_field(fields, "author", "creator"))
        articles.append(Article(title, url, description, source or feed_url, published, author, category))
    return articles


def fetch_feed(config: FeedConfig, timeout: int = DEFAULT_TIMEOUT) -> List[Article]:
    request = urllib.request.Request(config.url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return parse_feed(response.read(), config.url, config.source, config.category)


def canonical_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url.strip())
    return urllib.parse.urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/") or "/", parsed.query, ""))


def deduplicate(articles: Iterable[Article], seen_urls: Iterable[str] = ()) -> List[Article]:
    seen = {canonical_url(url) for url in seen_urls if url}
    result: List[Article] = []
    for article in articles:
        key = canonical_url(article.url)
        if key in seen:
            continue
        seen.add(key)
        result.append(article)
    return result


def slugify(title: str, max_length: int = 70) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not normalized:
        normalized = "tech-news"
    return normalized[:max_length].rstrip("-") or "tech-news"


def article_filename(article: Article, published_date: dt.date) -> str:
    digest = hashlib.sha256(canonical_url(article.url).encode("utf-8")).hexdigest()[:10]
    return f"{published_date.isoformat()}-{slugify(article.title)}-{digest}.md"


def existing_source_urls(posts_dir: Path) -> set[str]:
    urls: set[str] = set()
    for path in posts_dir.glob("*.md"):
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        urls.update(canonical_url(url) for url in re.findall(r"^source_url:\s*[\"']?(\S+?)[\"']?\s*$", content, re.MULTILINE))
    return urls


def untranslated_source_posts(posts_dir: Path) -> dict[str, Path]:
    posts: dict[str, Path] = {}
    for path in sorted(posts_dir.glob("*.md"), reverse=True):
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if "> 自动抓取/原文摘要" not in content:
            continue
        translation = re.search(r"^translation:\s*(.+?)\s*$", content, re.MULTILINE)
        if translation and translation.group(1).strip().strip("\"'") != "未翻译":
            continue
        match = re.search(r"^source_url:\s*[\"']?(\S+?)[\"']?\s*$", content, re.MULTILINE)
        if match:
            posts[canonical_url(match.group(1))] = path
    return posts


def article_from_generated_post(path: Path) -> Optional[Article]:
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return None
    frontmatter_match = re.match(r"\A---\s*\n(.*?)\n---\s*\n", content, re.DOTALL)
    if not frontmatter_match:
        return None
    frontmatter = frontmatter_match.group(1)

    def value(key: str) -> str:
        match = re.search(rf"^{re.escape(key)}:\s*(.*?)\s*$", frontmatter, re.MULTILINE)
        if not match:
            return ""
        raw = match.group(1)
        if raw.startswith('"'):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return raw.strip('"')
        return raw.strip("'")

    title = value("original_title") or value("title")
    url = value("source_url")
    if not title or not url:
        return None
    description_match = re.search(
        r"^### 原文摘要\s*\n+(.*?)(?:\n+\[阅读原文\]|\Z)",
        content[frontmatter_match.end():],
        re.MULTILINE | re.DOTALL,
    )
    category_match = re.search(r"^categories:\s*\n\s*-\s*(.*?)\s*$", frontmatter, re.MULTILINE)
    category = category_match.group(1).strip('"\'') if category_match else "技术/编程"
    return Article(
        title=title,
        url=url,
        description=description_match.group(1).strip() if description_match else "",
        source=value("source") or url,
        published=value("published_at"),
        author=value("author"),
        category=category,
    )


def yaml_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def split_translation_text(text: str, max_bytes: int = MYMEMORY_MAX_SEGMENT_BYTES) -> List[str]:
    """Split normalized text into service-sized chunks without breaking Unicode."""
    words = " ".join(text.split()).split(" ")
    chunks: List[str] = []
    current = ""
    for word in words:
        pieces: List[str] = []
        piece = ""
        for character in word:
            if len((piece + character).encode("utf-8")) > max_bytes:
                pieces.append(piece)
                piece = character
            else:
                piece += character
        if piece:
            pieces.append(piece)
        for part in pieces:
            candidate = f"{current} {part}".strip()
            if len(candidate.encode("utf-8")) > max_bytes and current:
                chunks.append(current)
                current = part
            else:
                current = candidate
    if current:
        chunks.append(current)
    return chunks


class MyMemoryTranslator:
    def __init__(self, char_budget: int = MYMEMORY_CHAR_BUDGET) -> None:
        self.remaining_chars = char_budget
        self.unavailable = False

    def _translate_segment(self, text: str) -> str:
        query = urllib.parse.urlencode({"q": text, "langpair": "en|zh-CN", "mt": "1"})
        request = urllib.request.Request(
            f"{MYMEMORY_URL}?{query}",
            headers={"User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(request, timeout=DEFAULT_TRANSLATION_TIMEOUT) as response:
            data = json.loads(response.read())
        translated = data.get("responseData", {}).get("translatedText", "")
        if data.get("responseStatus") != 200 or data.get("quotaFinished") or not translated:
            raise RuntimeError(data.get("responseDetails") or "translation service returned no translation")
        return html.unescape(translated).strip()

    def translate(self, text: str) -> Optional[str]:
        normalized = " ".join((text or "").split())
        if self.unavailable or not normalized or not re.search(r"[A-Za-z]", normalized):
            return None

        urls: List[str] = []

        def protect_url(match: re.Match[str]) -> str:
            urls.append(match.group(0))
            return f"MYMEMORYURLTOKEN{len(urls) - 1}END"

        protected = re.sub(r"https?://[^\s<>]+", protect_url, normalized)
        chunks = split_translation_text(protected)
        needed = sum(len(chunk) for chunk in chunks)
        if needed > self.remaining_chars:
            print("Warning: MyMemory free translation character budget exhausted; keeping this text in English.", file=sys.stderr)
            return None

        translated_chunks: List[str] = []
        for chunk in chunks:
            self.remaining_chars -= len(chunk)
            try:
                translated_chunks.append(self._translate_segment(chunk))
            except (OSError, ValueError, RuntimeError, urllib.error.URLError) as exc:
                self.unavailable = True
                print(f"Warning: MyMemory translation unavailable; keeping this text in English: {exc}", file=sys.stderr)
                return None
            time.sleep(0.2)

        translated = " ".join(translated_chunks)
        for index, url in enumerate(urls):
            translated = re.sub(
                rf"MYMEMORYURLTOKEN\s*{index}\s*END",
                lambda _: f" {url} ",
                translated,
                flags=re.IGNORECASE,
            )
        return " ".join(translated.split())


def render_post(
    article: Article,
    published_date: dt.date,
    translated_title: Optional[str] = None,
    translated_description: Optional[str] = None,
) -> str:
    title = translated_title or article.title
    description = article.description or "Feed 未提供摘要，请阅读原文。"
    has_translation = bool(translated_title or translated_description)
    if has_translation:
        notice = "> 自动抓取；中文译文由 MyMemory 免费机器翻译，未经人工校对。原文一并保留。\n\n"
        translation_status = "MyMemory（未经人工校对）"
    else:
        notice = "> 自动抓取/原文摘要；免费翻译不可用，因此保留原文。\n\n"
        translation_status = "未翻译"
    translated_sections = ""
    if translated_title:
        translated_sections += f"### 中文标题\n\n{translated_title}\n\n"
    translated_sections += f"### 原文标题\n\n{article.title}\n\n"
    if translated_description:
        translated_sections += f"### 中文摘要\n\n{translated_description}\n\n"
    translated_sections += f"### 原文摘要\n\n{description}\n\n"
    return (
        "---\n"
        "layout: post\n"
        f"title: {yaml_quote(title)}\n"
        f"original_title: {yaml_quote(article.title)}\n"
        f"translation: {yaml_quote(translation_status)}\n"
        "published: true\n"
        "categories:\n"
        f"  - {yaml_quote(article.category)}\n"
        "tags:\n"
        "  - 科技\n"
        f"date: {published_date.isoformat()}\n"
        f"source_url: {yaml_quote(article.url)}\n"
        f"source: {yaml_quote(article.source)}\n"
        f"author: {yaml_quote(article.author)}\n"
        f"published_at: {yaml_quote(article.published)}\n"
        "---\n\n"
        f"{notice}"
        f"**来源**：{article.source}  \n"
        f"**分类**：{article.category}  \n"
        f"**发布时间**：{article.published or 'Feed 未提供'}  \n\n"
        f"{translated_sections}"
        f"[阅读原文]({article.url})\n"
    )


def _feed_configs(feed_urls: Sequence[str]) -> List[FeedConfig]:
    defaults_by_url = {feed.url: feed for feed in DEFAULT_FEEDS}
    return [defaults_by_url.get(url.strip(), FeedConfig(url.strip(), url.strip(), "技术/编程")) for url in feed_urls if url.strip()]


def run(
    posts_dir: Path,
    feeds: Sequence[str],
    max_articles: int,
    translate_existing_only: bool = False,
) -> int:
    all_articles: List[Article] = []
    failures: List[str] = []
    if not translate_existing_only:
        for config in _feed_configs(feeds):
            try:
                articles = fetch_feed(config)
                print(f"Fetched {len(articles)} item(s) from {config.source}.")
                all_articles.extend(articles)
            except (OSError, ET.ParseError, ValueError) as exc:
                failures.append(f"{config.url}: {exc}")
                print(f"Warning: skipped feed {config.url}: {exc}", file=sys.stderr)
    if not all_articles and not translate_existing_only:
        detail = "; ".join(failures) or "feeds returned no valid entries"
        raise RuntimeError(f"No valid news items were fetched ({detail}).")
    unique_articles = deduplicate(all_articles)
    candidates = (
        []
        if translate_existing_only
        else deduplicate(unique_articles, existing_source_urls(posts_dir))[:max_articles]
    )
    untranslated_posts = untranslated_source_posts(posts_dir)
    if translate_existing_only:
        updates = []
        for path in list(untranslated_posts.values())[:max_articles]:
            article = article_from_generated_post(path)
            if article:
                updates.append((article, path))
            else:
                print(f"Warning: could not read generated article metadata from {path}; leaving it unchanged.", file=sys.stderr)
    else:
        updates = [
            (article, untranslated_posts[canonical_url(article.url)])
            for article in unique_articles
            if canonical_url(article.url) in untranslated_posts
        ][:max_articles]
    if not candidates and not updates:
        if failures:
            print("Warning: some feeds failed: " + "; ".join(failures), file=sys.stderr)
        print("No new articles to publish.")
        return 0
    today = dt.date.today()
    posts_dir.mkdir(parents=True, exist_ok=True)
    translator = MyMemoryTranslator()
    updated = 0
    for article in candidates:
        path = posts_dir / article_filename(article, today)
        if not path.exists():
            translated_title = translator.translate(article.title)
            translated_description = translator.translate(article.description)
            path.write_text(
                render_post(article, today, translated_title, translated_description),
                encoding="utf-8",
            )
    for article, path in updates:
        try:
            published_date = dt.date.fromisoformat(path.name[:10])
        except ValueError:
            print(f"Warning: cannot determine publication date for {path}; leaving it unchanged.", file=sys.stderr)
            continue
        translated_title = translator.translate(article.title)
        translated_description = translator.translate(article.description)
        if translated_title or translated_description:
            path.write_text(
                render_post(article, published_date, translated_title, translated_description),
                encoding="utf-8",
            )
            updated += 1
    if failures:
        print("Warning: some feeds failed: " + "; ".join(failures), file=sys.stderr)
    print(f"Published {len(candidates)} article(s).")
    if updated:
        print(f"Translated {updated} existing article(s).")
    return len(candidates)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posts-dir", type=Path, default=Path("_posts"))
    parser.add_argument("--feed", action="append", dest="feeds", help="Override feeds; repeat for multiple URLs.")
    parser.add_argument("--max-articles", type=int, default=int(os.getenv("NEWS_MAX_ARTICLES", DEFAULT_MAX_ARTICLES)))
    parser.add_argument(
        "--translate-existing",
        action="store_true",
        help="Only backfill translations for generated posts still present in the feeds.",
    )
    args = parser.parse_args(argv)
    feeds = args.feeds or tuple(filter(None, os.getenv("NEWS_FEEDS", ",".join(feed.url for feed in DEFAULT_FEEDS)).split(",")))
    if args.max_articles < 1:
        raise RuntimeError("--max-articles must be at least 1")
    return run(args.posts_dir, feeds, args.max_articles, args.translate_existing)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
