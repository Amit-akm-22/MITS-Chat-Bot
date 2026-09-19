"""
Auto Website Scraper for MITS Gwalior.
Crawls https://web.mitsgwalior.in/ recursively, extracts text content
from every page, and indexes it into the FAISS vector store with
source URLs preserved as citation metadata.
"""

import re
import uuid
import time
import logging
from urllib.parse import urljoin, urlparse, urldefrag
from pathlib import Path
from typing import Dict, List, Optional, Set
from collections import deque

import httpx
from bs4 import BeautifulSoup

from app.config import get_settings
from app.services.embeddings import generate_embeddings
from app.services.vector_store import get_vector_store
from app.utils.text_splitter import split_text_into_chunks

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Default config ───────────────────────────────────────
BASE_URL = "https://web.mitsgwalior.in/"
MAX_PAGES = 500
REQUEST_DELAY = 1.0  # seconds between requests (polite crawling)
REQUEST_TIMEOUT = 15
MIN_TEXT_LENGTH = 50  # skip pages with less than 50 chars of content

SKIP_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".rar", ".tar", ".gz", ".7z",
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico",
    ".mp4", ".mp3", ".avi", ".mov", ".wmv",
    ".css", ".js", ".json", ".xml", ".woff", ".woff2", ".ttf", ".eot",
}

SKIP_PATTERNS = [
    r"logout", r"login", r"wp-admin", r"wp-json", r"feed",
    r"#", r"javascript:", r"mailto:", r"tel:",
]


class MITSWebScraper:
    """
    Breadth-first crawler for the MITS Gwalior website.
    Extracts text from each page and indexes it with the source URL
    so every RAG answer can cite the original web page.
    """

    def __init__(self, base_url: str = BASE_URL, max_pages: int = MAX_PAGES):
        self.base_url = base_url.rstrip("/")
        self.domain = urlparse(base_url).netloc
        self.max_pages = max_pages
        self.visited: Set[str] = set()
        self.scraped_pages: List[Dict] = []
        self.errors: List[Dict] = []

    # ── URL helpers ──────────────────────────────────────

    def _normalize_url(self, url: str) -> str:
        """Remove fragments and trailing slashes for deduplication."""
        url, _ = urldefrag(url)
        url = url.rstrip("/")
        return url

    def _is_valid_url(self, url: str) -> bool:
        """Check if URL belongs to the MITS domain and isn't a binary file."""
        parsed = urlparse(url)

        # Must be same domain
        if parsed.netloc and parsed.netloc != self.domain:
            return False

        # Skip binary/asset extensions
        path_lower = parsed.path.lower()
        if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
            return False

        # Skip patterns
        url_lower = url.lower()
        if any(pat in url_lower for pat in SKIP_PATTERNS):
            return False

        return True

    # ── Content extraction ───────────────────────────────

    def _extract_content(self, html: str, url: str) -> dict:
        """
        Parse HTML and extract clean text content + metadata.
        Removes navigation, footer, scripts, and style elements.
        """
        soup = BeautifulSoup(html, "html.parser")

        # Extract page title
        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else ""

        # Extract meta description
        meta_desc = ""
        meta_tag = soup.find("meta", attrs={"name": "description"})
        if meta_tag:
            meta_desc = meta_tag.get("content", "")

        # Remove non-content elements
        for tag in soup(["script", "style", "nav", "footer", "header",
                         "aside", "iframe", "noscript", "form"]):
            tag.decompose()

        # Try to find main content area
        main_content = (
            soup.find("main")
            or soup.find("article")
            or soup.find("div", class_=re.compile(r"content|main|body", re.I))
            or soup.find("div", id=re.compile(r"content|main|body", re.I))
            or soup.body
        )

        if not main_content:
            main_content = soup

        # Get clean text
        text = main_content.get_text(separator="\n", strip=True)

        # Clean up excessive whitespace
        text = re.sub(r'\n{3,}', '\n\n', text)
        text = re.sub(r' {2,}', ' ', text)

        # Extract internal links for crawling
        links = set()
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            absolute_url = urljoin(url, href)
            normalized = self._normalize_url(absolute_url)
            if self._is_valid_url(normalized):
                links.add(normalized)

        return {
            "title": title,
            "meta_description": meta_desc,
            "text": text.strip(),
            "links": links,
            "url": url,
        }

    # ── Crawling ─────────────────────────────────────────

    async def crawl(self) -> List[Dict]:
        """
        BFS crawl of the MITS website.
        Returns list of scraped page dicts with text + metadata.
        """
        queue = deque([self._normalize_url(self.base_url)])
        self.visited = set()
        self.scraped_pages = []
        self.errors = []

        logger.info(f"Starting crawl of {self.base_url} (max {self.max_pages} pages)")

        async with httpx.AsyncClient(
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
            verify=False,  # Some college sites have cert issues
            headers={
                "User-Agent": "MITS-AI-Chatbot/1.0 (Educational; +https://mitsgwalior.in)",
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.9",
            },
        ) as client:
            while queue and len(self.scraped_pages) < self.max_pages:
                url = queue.popleft()

                if url in self.visited:
                    continue

                self.visited.add(url)

                try:
                    response = await client.get(url)

                    # Only process HTML pages
                    content_type = response.headers.get("content-type", "")
                    if "text/html" not in content_type:
                        continue

                    if response.status_code != 200:
                        self.errors.append({"url": url, "status": response.status_code})
                        continue

                    # Extract content
                    page_data = self._extract_content(response.text, url)

                    # Skip pages with very little text
                    if len(page_data["text"]) < MIN_TEXT_LENGTH:
                        continue

                    self.scraped_pages.append({
                        "url": url,
                        "title": page_data["title"],
                        "meta_description": page_data["meta_description"],
                        "text": page_data["text"],
                    })

                    logger.info(
                        f"[{len(self.scraped_pages)}/{self.max_pages}] "
                        f"Scraped: {page_data['title'][:60]} ({url})"
                    )

                    # Add new links to queue
                    for link in page_data["links"]:
                        if link not in self.visited:
                            queue.append(link)

                    # Polite delay between requests
                    import asyncio
                    await asyncio.sleep(REQUEST_DELAY)

                except httpx.TimeoutException:
                    self.errors.append({"url": url, "error": "timeout"})
                    logger.warning(f"Timeout: {url}")
                except Exception as e:
                    self.errors.append({"url": url, "error": str(e)})
                    logger.warning(f"Error scraping {url}: {e}")

        logger.info(
            f"Crawl complete: {len(self.scraped_pages)} pages scraped, "
            f"{len(self.errors)} errors, {len(self.visited)} URLs visited"
        )
        return self.scraped_pages

    # ── Indexing ─────────────────────────────────────────

    async def index_scraped_pages(self, pages: List[Dict] = None) -> Dict:
        """
        Chunk, embed, and index all scraped pages into FAISS.
        Each chunk preserves the source URL for citation.
        """
        if pages is None:
            pages = self.scraped_pages

        if not pages:
            return {"status": "empty", "chunks_indexed": 0, "pages_processed": 0}

        vector_store = get_vector_store()
        total_chunks = 0
        pages_processed = 0

        for page in pages:
            try:
                # Combine title + description + body for richer context
                full_text = ""
                if page["title"]:
                    full_text += f"{page['title']}\n\n"
                if page.get("meta_description"):
                    full_text += f"{page['meta_description']}\n\n"
                full_text += page["text"]

                # Split into chunks
                chunks = split_text_into_chunks(
                    full_text,
                    chunk_size=settings.CHUNK_SIZE,
                    overlap=settings.CHUNK_OVERLAP,
                )

                if not chunks:
                    continue

                # Generate embeddings
                embeddings = generate_embeddings(chunks)

                # Build metadata — source_url is the key for citations
                doc_id = str(uuid.uuid4())
                page_title = page["title"] or urlparse(page["url"]).path or "MITS Web Page"

                metadatas = [
                    {
                        "text": chunk,
                        "document_id": doc_id,
                        "filename": page_title,
                        "chunk_index": i,
                        "source_url": page["url"],  # ← Citation URL
                        "category": "website",
                    }
                    for i, chunk in enumerate(chunks)
                ]

                # Store in FAISS
                vector_store.add_documents(embeddings, metadatas)
                total_chunks += len(chunks)
                pages_processed += 1

            except Exception as e:
                logger.error(f"Error indexing page {page['url']}: {e}")

        logger.info(
            f"Indexing complete: {pages_processed} pages → {total_chunks} chunks"
        )

        return {
            "status": "completed",
            "pages_processed": pages_processed,
            "chunks_indexed": total_chunks,
            "total_vectors": vector_store.index.ntotal,
        }


# ── Convenience function ─────────────────────────────────

async def scrape_and_index_mits_website(
    base_url: str = BASE_URL,
    max_pages: int = MAX_PAGES,
) -> dict:
    """
    One-call function: crawl the MITS website and index everything.
    Returns stats about pages scraped and chunks indexed.
    """
    start = time.time()

    scraper = MITSWebScraper(base_url=base_url, max_pages=max_pages)
    pages = await scraper.crawl()
    result = await scraper.index_scraped_pages(pages)

    elapsed = round(time.time() - start, 1)
    result["elapsed_seconds"] = elapsed
    result["errors"] = len(scraper.errors)
    result["urls_visited"] = len(scraper.visited)

    logger.info(f"Full scrape+index completed in {elapsed}s")
    return result
