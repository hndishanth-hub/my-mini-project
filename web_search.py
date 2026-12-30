import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import requests
from ddgs import DDGS
from ddgs.exceptions import DDGSException


_QUERY_STOPWORDS = {
    "a", "about", "an", "and", "are", "as", "at", "be", "by", "can",
    "could", "current", "detailed", "did", "do", "does", "explain",
    "explanation", "for", "from", "give", "help", "how", "i", "in",
    "information", "is", "it", "me", "of", "on", "or", "please",
    "show", "tell", "that", "the", "this", "to", "what", "when",
    "where", "which", "who", "why", "with", "would",
}
_CAMPUS_TERMS = {
    "appear", "appearance", "building", "buildings", "campus", "facility",
    "facilities", "good", "infrastructure", "look", "looks", "looking",
    "photo", "photos", "review", "reviews",
}
_PREVIOUS_TOPIC_TERMS = {
    "cse", "computer", "department", "engineering", "hod", "head",
    "principal", "science",
}


def _search_query(query: str, context: str = "") -> str:
    words = re.findall(r"[A-Za-z0-9]+", f"{context} {query}")
    words = ["institute" if word.lower() == "institue" else word for word in words]
    keywords = []
    seen_words = set()
    for word in words:
        normalized_word = word.lower()
        if normalized_word not in _QUERY_STOPWORDS and normalized_word not in seen_words:
            keywords.append(word)
            seen_words.add(normalized_word)

    lowered_query = {word.lower() for word in re.findall(r"[A-Za-z0-9]+", query)}
    lowered_all = {word.lower() for word in words}
    institution_words = {"college", "institute", "school", "university"}
    appearance_question = bool(lowered_query & _CAMPUS_TERMS)
    has_institution = bool(lowered_all & institution_words)
    if appearance_question and has_institution:
        entity_words = [
            word for word in keywords
            if word.lower() not in _CAMPUS_TERMS | _PREVIOUS_TOPIC_TERMS
        ][:6]
        return " ".join(entity_words + ["campus", "facilities", "photos", "reviews"])

    return " ".join(keywords[:8]) or query[:200]


class _ArticleText(HTMLParser):
    ignored_tags = {
        "aside", "footer", "form", "head", "header", "nav", "script",
        "style", "svg", "noscript",
    }
    void_tags = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }
    block_tags = {
        "article", "blockquote", "br", "div", "h1", "h2", "h3", "h4",
        "li", "main", "p", "section", "td", "th", "tr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.ignored_stack: list[str] = []
        self.title_parts: list[str] = []
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.ignored_stack:
            if tag not in self.void_tags:
                self.ignored_stack.append(tag)
            return
        if tag in self.ignored_tags:
            self.ignored_stack.append(tag)
            return
        if tag == "title":
            self.in_title = True
        if tag in self.block_tags:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self.ignored_stack:
            if tag in self.ignored_stack:
                index = len(self.ignored_stack) - 1 - self.ignored_stack[::-1].index(tag)
                del self.ignored_stack[index:]
            return
        if tag == "title":
            self.in_title = False
        if tag in self.block_tags:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.ignored_stack:
            return
        if self.in_title:
            self.title_parts.append(data)
        self.parts.append(data)


def _public_web_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 80, 443)
        ):
            return False

        default_port = 443 if parsed.scheme == "https" else 80
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or default_port, type=socket.SOCK_STREAM)
        return bool(addresses) and all(
            ipaddress.ip_address(address[4][0]).is_global
            for address in addresses
        )
    except (ValueError, socket.gaierror, UnicodeError):
        return False


def _fetch_article(url: str) -> tuple[str, str] | None:
    current_url = url
    headers = {"User-Agent": "DishanthAI/1.0 (web search; article text retrieval)"}

    for _ in range(4):
        if not _public_web_url(current_url):
            return None

        with requests.get(
            current_url,
            headers=headers,
            timeout=(2.5, 3.5),
            stream=True,
            allow_redirects=False,
        ) as response:
            if response.is_redirect:
                location = response.headers.get("Location")
                if not location:
                    return None
                current_url = urljoin(current_url, location)
                continue

            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                return None

            body = bytearray()
            for part in response.iter_content(chunk_size=16384):
                body.extend(part)
                if len(body) > 1_000_000:
                    break

            parser = _ArticleText()
            parser.feed(bytes(body).decode(response.encoding or "utf-8", errors="replace"))
            text = " ".join(" ".join(parser.parts).split())
            title = " ".join(" ".join(parser.title_parts).split())
            return title, text[:12000]

    return None


def search_web(query: str, context: str = "") -> list[dict[str, str]]:
    normalized_query = _search_query(query, context)
    with DDGS(timeout=8) as search:
        try:
            results = search.text(normalized_query, max_results=5)
        except DDGSException:
            if len(normalized_query.split()) < 4:
                raise
            try:
                results = search.text(" ".join(normalized_query.split()[:4]), max_results=5)
            except DDGSException:
                image_results = search.images(normalized_query, max_results=5)
                results = [
                    {
                        "href": result.get("url", ""),
                        "title": result.get("title", ""),
                        "body": result.get("title", ""),
                    }
                    for result in image_results
                ]

    articles: list[dict[str, str]] = []
    for result_index, result in enumerate(results):
        url = str(result.get("href") or result.get("url") or "").strip()
        title = str(result.get("title", "")).strip() or "Web search result"
        snippet = str(result.get("body", "")).strip() or title
        if not url or not snippet or not _public_web_url(url):
            continue

        content = snippet
        if result_index < 3:
            try:
                article = _fetch_article(url)
            except requests.RequestException:
                article = None
            if article and article[1]:
                title = article[0] or title
                content = article[1]

        articles.append({"title": title[:300], "url": url, "content": content})
        if len(articles) == 5:
            break

    return articles


def search_images(query: str, context: str = "") -> list[dict[str, str]]:
    normalized_query = _search_query(query, context)
    with DDGS(timeout=8) as search:
        results = search.images(normalized_query, max_results=6)

    images: list[dict[str, str]] = []
    seen_urls = set()
    for result in results:
        image_url = str(result.get("image", "")).strip()
        source_url = str(result.get("url", "")).strip()
        if (
            not image_url
            or not source_url
            or urlsplit(image_url).scheme != "https"
            or urlsplit(source_url).scheme != "https"
            or image_url in seen_urls
            or not _public_web_url(image_url)
            or not _public_web_url(source_url)
        ):
            continue

        thumbnail_url = str(result.get("thumbnail", "")).strip()
        if not thumbnail_url or urlsplit(thumbnail_url).scheme != "https" or not _public_web_url(thumbnail_url):
            thumbnail_url = image_url

        host = urlsplit(source_url).hostname or str(result.get("source", ""))
        images.append({
            "title": str(result.get("title", "")).strip()[:240] or "Image result",
            "image_url": image_url,
            "thumbnail_url": thumbnail_url,
            "source_url": source_url,
            "source": host[:120],
        })
        seen_urls.add(image_url)
        if len(images) == 6:
            break

    return images


__all__ = ["DDGSException", "search_images", "search_web"]
