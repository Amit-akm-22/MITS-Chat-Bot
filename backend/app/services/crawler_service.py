"""
Smart Crawler Service — Crawl4AI (browser rendering) + Trafilatura (cleanup).

Pipeline per page:
  1. Crawl4AI AsyncWebCrawler  → renders JavaScript, extracts markdown + links
  2. Trafilatura (second pass)  → boilerplate removal on raw HTML (if available)
  3. URL normalisation          → canonical dedup, fragment removal
  4. Domain allowlist           → only MITS-owned domains are crawled
  5. Sitemap seeding            → /robots.txt → /sitemap.xml for orphan discovery
  6. PDF collection             → separate list, NOT parsed as HTML

This replaces the previous httpx-based stub that never executed JavaScript.
`ingestion_pipeline.crawl_and_ingest()` continues to work without changes:
it reads  crawler.scraped_pages / crawler.pdf_urls / crawler.errors  exactly
as before.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import xml.etree.ElementTree as ET
from collections import deque
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set
from urllib.parse import urljoin, urlparse, urlunparse, urldefrag, parse_qs, urlencode

import httpx
import trafilatura

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

# ── Constants ────────────────────────────────────────────

REQUEST_TIMEOUT = getattr(settings, "SCRAPER_TIMEOUT", 30)
MIN_TEXT_LENGTH = 80          # chars; pages shorter than this are skipped
MAX_QUEUE_SIZE  = 50_000      # hard safety cap on BFS queue
_BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# Trusted MITS domains — the crawler will NEVER follow links outside this set.
_raw_allowed = getattr(
    settings,
    "SCRAPER_ALLOWED_DOMAINS",
    "mitsgwalior.in,www.mitsgwalior.in,web.mitsgwalior.in",
)
ALLOWED_DOMAINS: Set[str] = {d.strip().lower() for d in _raw_allowed.split(",") if d.strip()}

# File extensions to skip outright (not even queued).
SKIP_EXTENSIONS: Set[str] = {
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".zip", ".rar", ".tar", ".gz", ".7z",
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".ico",
    ".mp4", ".mp3", ".avi", ".mov", ".wmv",
    ".css", ".js", ".json", ".xml", ".woff", ".woff2", ".ttf", ".eot",
}

# URL patterns that signal crawler traps / irrelevant pages.
SKIP_URL_PATTERNS: List[str] = [
    r"logout", r"login", r"/wp-admin", r"/wp-json", r"/feed",
    r"javascript:", r"mailto:", r"tel:", r"#",
    r"/cart", r"/checkout", r"/account",
    r"[?&](session|sid|PHPSESSID|token|auth)=",
    r"[?&](year|month|day|date)=\d",   # calendar trap
    r"/page/\d{3,}",                    # deep pagination (>99 pages)
    r"\?.*\?",                          # double-query-string weirdness
]
_SKIP_RE = re.compile("|".join(SKIP_URL_PATTERNS), re.IGNORECASE)

# Query parameters that do NOT change content meaningfully — strip them.
NOISE_QUERY_PARAMS: Set[str] = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "ref", "referrer", "fbclid", "gclid", "mc_eid",
}


# ── URL helpers ──────────────────────────────────────────

def _normalize_url(url: str) -> str:
    """
    Return a canonical URL string.
    - Remove fragment (#section)
    - Normalize trailing slash (remove it)
    - Strip known noise query params
    - Lower-case scheme + host
    """
    url, _ = urldefrag(url)
    parsed = urlparse(url)

    # Strip noise query params
    if parsed.query:
        qs = parse_qs(parsed.query, keep_blank_values=True)
        qs_clean = {k: v for k, v in qs.items() if k.lower() not in NOISE_QUERY_PARAMS}
        clean_query = urlencode(qs_clean, doseq=True)
    else:
        clean_query = ""

    normalized = urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        parsed.path.rstrip("/"),
        parsed.params,
        clean_query,
        "",   # fragment removed
    ))
    return normalized


def _domain(url: str) -> str:
    return urlparse(url).netloc.lower()


def _is_allowed_domain(url: str) -> bool:
    """True if URL belongs to one of the trusted MITS domains."""
    netloc = _domain(url)
    return netloc in ALLOWED_DOMAINS or any(netloc.endswith("." + d) for d in ALLOWED_DOMAINS)


def _is_pdf(url: str) -> bool:
    path = urlparse(url).path.lower()
    return path.endswith(".pdf")


def _should_skip(url: str) -> bool:
    """True if URL should be completely ignored (not HTML, trap, wrong domain, etc.)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return True
    path_lower = parsed.path.lower()
    if any(path_lower.endswith(ext) for ext in SKIP_EXTENSIONS):
        return True
    if _SKIP_RE.search(url):
        return True
    return False


# ── Sitemap helpers ──────────────────────────────────────

async def _fetch_text(url: str, verify_ssl: bool = True) -> Optional[str]:
    """Lightweight HTTP GET for robots.txt / sitemap.xml (no browser needed)."""
    headers = {"User-Agent": _BROWSER_UA}
    for verify_opt in ((True, False) if verify_ssl else (False,)):
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(5.0, connect=4.0),
                follow_redirects=True,
                verify=verify_opt,
            ) as c:
                r = await c.get(url, headers=headers)
                if r.status_code == 200:
                    return r.text
                return None
        except Exception as e:
            if verify_opt and ("certificate" in str(e).lower() or "ssl" in str(e).lower()):
                continue
            return None
    return None


async def _discover_sitemap_urls(base_url: str, verify_ssl: bool = True) -> List[str]:
    """
    Parse robots.txt → sitemap location, then parse sitemap.xml.
    Returns a list of normalized page URLs belonging to allowed domains.
    """
    origin = "{0.scheme}://{0.netloc}".format(urlparse(base_url))
    sitemap_url = f"{origin}/sitemap.xml"

    # Try robots.txt first for Sitemap: directive
    robots = await _fetch_text(f"{origin}/robots.txt", verify_ssl)
    if robots:
        for line in robots.splitlines():
            if line.lower().startswith("sitemap:"):
                candidate = line.split(":", 1)[1].strip()
                if candidate:
                    sitemap_url = candidate
                    break

    xml_content = await _fetch_text(sitemap_url, verify_ssl)
    if not xml_content:
        return []

    urls: List[str] = []
    try:
        root = ET.fromstring(xml_content)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        for loc in root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc"):
            loc_text = (loc.text or "").strip()
            if loc_text and _is_allowed_domain(loc_text):
                urls.append(_normalize_url(loc_text))
    except ET.ParseError:
        pass

    logger.info(f"Sitemap: discovered {len(urls)} URLs from {sitemap_url}")
    return urls


# ── Trafilatura cleanup ───────────────────────────────────

def _trafilatura_extract(html: str) -> Optional[str]:
    """
    Second-pass content extraction using Trafilatura.
    Returns clean text or None if extraction fails / too short.
    """
    try:
        text = trafilatura.extract(
            html,
            include_comments=False,
            include_tables=True,
            include_links=False,
            output_format="txt",
            favor_precision=True,
            no_fallback=False,
        )
        if text and len(text.strip()) >= MIN_TEXT_LENGTH:
            return text.strip()
    except Exception as e:
        logger.debug(f"Trafilatura extraction failed: {e}")
    return None


# ── SmartCrawler ─────────────────────────────────────────

class SmartCrawler:
    """
    Production-quality BFS crawler for the MITS Gwalior website.

    Uses Crawl4AI's AsyncWebCrawler for JavaScript rendering (Playwright/Chromium).
    Trafilatura provides a second-pass boilerplate cleanup where the raw HTML is
    returned by Crawl4AI; otherwise falls back to Crawl4AI's own extracted markdown.

    Public interface (unchanged from original):
        await crawler.crawl()  →  List[{"url", "title", "text"}]
        crawler.pdf_urls       →  List[str]
        crawler.errors         →  List[{"url", "error"}]
    """

    def __init__(
        self,
        base_url: str = None,
        max_pages: int = None,
        seed_urls: List[str] = None,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
        should_cancel: Optional[Callable[[], bool]] = None,
        on_page: Optional[Callable[[Dict[str, Any]], Awaitable[None]]] = None,
    ):
        self.base_url      = _normalize_url((base_url or settings.SCRAPER_BASE_URL).rstrip("/"))
        self.max_pages     = max_pages or settings.SCRAPER_MAX_PAGES
        self.verify_ssl    = getattr(settings, "SCRAPER_VERIFY_SSL", True)
        self.seed_urls     = [_normalize_url(u) for u in (seed_urls or [])]
        self.on_progress   = on_progress
        self.should_cancel = should_cancel
        self.on_page       = on_page

        # State reset on each crawl() call
        self.visited:       Set[str]   = set()
        self.scraped_pages: List[Dict] = []
        self.pdf_urls:      List[str]  = []
        self.errors:        List[Dict] = []

    def _emit_progress(self, payload: Dict[str, Any]) -> None:
        if self.on_progress is not None:
            try:
                self.on_progress(payload)
            except Exception as e:
                logger.debug(f"Crawl progress callback ignored error: {e}")

    async def _emit_page(self, page_data: Dict[str, Any]) -> None:
        if self.on_page is not None:
            try:
                await self.on_page(page_data)
            except Exception as e:
                logger.warning(f"Real-time page handler failed for {page_data.get('url', '?')}: {e}")

    def _is_cancelled(self) -> bool:
        return bool(self.should_cancel is not None and self.should_cancel())

    # ── Public API ───────────────────────────────────────

    async def crawl(self) -> List[Dict]:
        """
        BFS crawl with Crawl4AI browser rendering.

        Returns list of dicts  {"url": str, "title": str, "text": str}
        that are passed directly to ingestion_pipeline.crawl_and_ingest().
        """
        self.visited       = set()
        self.scraped_pages = []
        self.pdf_urls      = []
        self.errors        = []

        # ── Step 1: Seed the queue ────────────────────────
        start_norm = _normalize_url(self.base_url)
        queue: deque[str] = deque([start_norm])

        # Sitemap seeding (best-effort; failures never abort the crawl)
        self._emit_progress({
            "status": "discovering",
            "phase": "Discovering robots.txt & sitemap.xml...",
            "current_url": self.base_url,
            "queue_remaining": len(queue),
        })
        try:
            sitemap_urls = await _discover_sitemap_urls(self.base_url, self.verify_ssl)
            for u in sitemap_urls:
                if u not in queue and u != start_norm:
                    queue.append(u)
            if sitemap_urls:
                logger.info(f"Sitemap seeded {len(sitemap_urls)} additional URLs into queue")
                self._emit_progress({
                    "event": ("info", f"Sitemap discovered {len(sitemap_urls)} URL(s)"),
                    "queue_remaining": len(queue),
                    "discovered_total": len(queue),
                })
        except Exception as e:
            logger.warning(f"Sitemap discovery failed (non-fatal): {e}")

        # Manual seed URLs — injected at the FRONT of the queue so they are
        # crawled before BFS-discovered links (highest priority).
        if self.seed_urls:
            seed_deque: deque[str] = deque()
            for u in self.seed_urls:
                if u not in queue:
                    seed_deque.append(u)
            seed_deque.extend(queue)   # existing queue goes after seeds
            queue = seed_deque
            logger.info(f"Manual seed URLs injected: {len(self.seed_urls)} URLs at front of queue")

        self._emit_progress({
            "status": "crawling",
            "phase": "Crawling website pages...",
            "queue_remaining": len(queue),
            "discovered_total": len(queue),
        })

        logger.info("=" * 60)
        logger.info("WEB CRAWL")
        logger.info("=" * 60)
        logger.info(f"Start URL  : {self.base_url}")
        logger.info(f"Max pages  : {self.max_pages}")
        logger.info(f"Domains    : {', '.join(sorted(ALLOWED_DOMAINS))}")
        logger.info(f"Queue seed : {len(queue)} URL(s)")

        # ── Step 2: Import and configure Crawl4AI ─────────
        try:
            from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode
            _crawl4ai_full = True
        except ImportError:
            # Graceful fallback: try bare import (older versions)
            try:
                from crawl4ai import AsyncWebCrawler
                BrowserConfig = None
                CrawlerRunConfig = None
                CacheMode = None
                _crawl4ai_full = False
                logger.warning(
                    "crawl4ai imported without BrowserConfig/CrawlerRunConfig — "
                    "using legacy single-arg API"
                )
            except ImportError:
                logger.warning(
                    "crawl4ai not installed — falling back to httpx + trafilatura crawler."
                )
                return await self._crawl_with_httpx(queue)

        # Build configs
        if _crawl4ai_full and BrowserConfig is not None:
            browser_cfg = BrowserConfig(
                headless=True,
                verbose=False,
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                ignore_https_errors=not self.verify_ssl,
            )
            run_cfg = CrawlerRunConfig(
                cache_mode=CacheMode.BYPASS,
                word_count_threshold=10,
                process_iframes=False,
                remove_overlay_elements=True,
                page_timeout=REQUEST_TIMEOUT * 1000,
                delay_before_return_html=2.0, # extra wait
                simulate_user=True,
                magic=True, # enables stealth mode
            )

        else:
            browser_cfg = None
            run_cfg     = None

        # ── Step 3: BFS crawl loop ─────────────────────────
        pages_discovered = 0

        try:
            crawler_kwargs = {"config": browser_cfg} if browser_cfg is not None else {}
            async with AsyncWebCrawler(**crawler_kwargs) as crawler:
                while queue and len(self.scraped_pages) < self.max_pages:
                    if self._is_cancelled():
                        logger.info("Crawl4AI loop stopped cleanly on cancellation request")
                        break

                    # Safety: cap queue to avoid memory issues with large sites
                    if len(queue) > MAX_QUEUE_SIZE:
                        logger.warning(f"Queue exceeded {MAX_QUEUE_SIZE} — trimming")
                        queue = deque(list(queue)[:MAX_QUEUE_SIZE])

                    url = queue.popleft()

                    # ── Skip checks ───────────────────────
                    if url in self.visited:
                        continue

                    if not _is_allowed_domain(url):
                        continue

                    if _should_skip(url):
                        continue

                    # PDFs: collect separately, don't parse as HTML
                    if _is_pdf(url):
                        norm_pdf = _normalize_url(url)
                        if norm_pdf not in self.pdf_urls:
                            self.pdf_urls.append(norm_pdf)
                            logger.info(f"PDF discovered: {norm_pdf}")
                        continue

                    self.visited.add(url)
                    pages_discovered += 1
                    self._emit_progress({
                        "status": "crawling",
                        "phase": f"Fetching {url}",
                        "current_url": url,
                        "visited_count": len(self.visited),
                        "scraped_count": len(self.scraped_pages),
                        "queue_remaining": len(queue),
                        "discovered_total": len(self.visited) + len(queue),
                        "pdfs_discovered": len(self.pdf_urls),
                        "errors_count": len(self.errors),
                    })

                    # ── Crawl4AI fetch + render ────────────
                    try:
                        arun_kwargs = {"config": run_cfg} if run_cfg is not None else {}
                        result = await crawler.arun(url=url, **arun_kwargs)
                    except Exception as e:
                        self.errors.append({"url": url, "error": f"crawl4ai: {e}"})
                        logger.warning(f"Crawl4AI error on {url}: {e}")
                        self._emit_progress({
                            "errors_count": len(self.errors),
                            "event": ("warn", f"Crawl error on {url}: {e}"),
                        })
                        await asyncio.sleep(0.3)
                        continue

                    if not result.success:
                        err_msg = getattr(result, "error_message", "unknown error")
                        self.errors.append({"url": url, "error": err_msg})
                        logger.warning(f"Crawl failed [{url}]: {err_msg}")
                        self._emit_progress({
                            "errors_count": len(self.errors),
                            "event": ("warn", f"Failed ({err_msg}) on {url}"),
                        })
                        continue

                    # ── Content extraction ─────────────────
                    page_data = self._extract_page_data(result, url)
                    if page_data is None:
                        continue   # too short / extraction failed

                    # ── Link discovery from rendered page ──
                    new_links = self._extract_links(result, url)
                    for link in new_links:
                        if link not in self.visited and len(queue) < MAX_QUEUE_SIZE:
                            queue.append(link)

                    # ── Record page ────────────────────────
                    self.scraped_pages.append(page_data)
                    logger.info(
                        f"[{len(self.scraped_pages)}/{self.max_pages}] "
                        f"{page_data['title'][:70]}  ({url})"
                    )
                    self._emit_progress({
                        "visited_count": len(self.visited),
                        "scraped_count": len(self.scraped_pages),
                        "queue_remaining": len(queue),
                        "discovered_total": len(self.visited) + len(queue),
                        "pdfs_discovered": len(self.pdf_urls),
                        "event": ("info", f"Scraped [{len(self.scraped_pages)}/{self.max_pages}] {page_data['title'][:70]}"),
                    })
                    await self._emit_page(page_data)

                    # Polite delay
                    await asyncio.sleep(settings.SCRAPER_DELAY)

        except RuntimeError:
            raise   # re-raise missing-crawl4ai errors
        except Exception as e:
            logger.error(f"Crawl loop terminated unexpectedly: {e}", exc_info=True)

        # ── Step 4: Summary ───────────────────────────────
        logger.info("=" * 60)
        logger.info("CRAWL COMPLETE")
        logger.info("=" * 60)
        logger.info(f"Pages discovered : {pages_discovered}")
        logger.info(f"Pages crawled    : {len(self.visited)}")
        logger.info(f"Pages ingested   : {len(self.scraped_pages)}")
        logger.info(f"Pages skipped    : {pages_discovered - len(self.scraped_pages) - len(self.errors)}")
        logger.info(f"PDFs discovered  : {len(self.pdf_urls)}")
        logger.info(f"Errors           : {len(self.errors)}")

        return self.scraped_pages

    async def _crawl_with_httpx(self, queue: deque, visited: Optional[Set[str]] = None) -> List[Dict]:
        """Lightweight httpx + BeautifulSoup + trafilatura fallback when Crawl4AI is unavailable."""
        from bs4 import BeautifulSoup

        if visited is not None and visited is not self.visited:
            self.visited.update(visited)

        self._emit_progress({
            "status": "crawling",
            "phase": "Crawling website pages (HTTP scraper)...",
            "queue_remaining": len(queue),
            "discovered_total": len(self.visited) + len(queue),
        })

        http_timeout = httpx.Timeout(float(REQUEST_TIMEOUT), connect=5.0, read=12.0)
        http_headers = {
            "User-Agent": _BROWSER_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        verify_mode = self.verify_ssl
        client = httpx.AsyncClient(
            timeout=http_timeout,
            follow_redirects=True,
            verify=verify_mode,
            headers=http_headers,
        )
        try:
            while queue and len(self.scraped_pages) < self.max_pages and len(self.visited) < MAX_QUEUE_SIZE:
                if self._is_cancelled():
                    logger.info("HTTP crawler loop stopped cleanly on cancellation request")
                    break

                url = queue.popleft()
                norm_url = _normalize_url(url)
                if norm_url in self.visited or not _is_allowed_domain(norm_url) or _should_skip(norm_url):
                    continue
                if _is_pdf(norm_url):
                    if norm_url not in self.pdf_urls:
                        self.pdf_urls.append(norm_url)
                    continue

                self.visited.add(norm_url)
                self._emit_progress({
                    "status": "crawling",
                    "phase": f"Fetching {norm_url}",
                    "current_url": norm_url,
                    "visited_count": len(self.visited),
                    "scraped_count": len(self.scraped_pages),
                    "queue_remaining": len(queue),
                    "discovered_total": len(self.visited) + len(queue),
                    "pdfs_discovered": len(self.pdf_urls),
                    "errors_count": len(self.errors),
                })

                try:
                    try:
                        resp = await client.get(norm_url)
                    except Exception as ssl_exc:
                        err_txt = f"{type(ssl_exc).__name__} {ssl_exc}".lower()
                        if verify_mode and ("certificate" in err_txt or "ssl" in err_txt):
                            verify_mode = False
                            await client.aclose()
                            client = httpx.AsyncClient(
                                timeout=http_timeout,
                                follow_redirects=True,
                                verify=False,
                                headers=http_headers,
                            )
                            self._emit_progress({
                                "event": ("info", f"Retrying {norm_url} with relaxed SSL verification (incomplete MITS cert chain)"),
                            })
                            resp = await client.get(norm_url)
                        else:
                            raise

                    ctype = resp.headers.get("content-type", "").lower()
                    if "application/pdf" in ctype or norm_url.lower().endswith(".pdf"):
                        if norm_url not in self.pdf_urls:
                            self.pdf_urls.append(norm_url)
                        continue
                    if "text/html" not in ctype:
                        continue

                    html = resp.text
                    soup = BeautifulSoup(html, "lxml")
                    title = (soup.title.string.strip() if soup.title and soup.title.string else "") or norm_url
                    text = trafilatura.extract(html, include_tables=True, include_links=False) or ""
                    page_data = None
                    if len(text.strip()) >= MIN_TEXT_LENGTH:
                        page_data = {
                            "url": norm_url,
                            "title": title[:300],
                            "text": text.strip(),
                            "content_hash": hashlib.md5(text.strip().encode("utf-8")).hexdigest(),
                            "crawled_at": datetime.now(timezone.utc).isoformat(),
                        }
                        self.scraped_pages.append(page_data)

                    for a in soup.find_all("a", href=True):
                        nxt = _normalize_url(urljoin(norm_url, a["href"]))
                        if nxt not in self.visited and _is_allowed_domain(nxt) and not _should_skip(nxt):
                            if _is_pdf(nxt):
                                if nxt not in self.pdf_urls:
                                    self.pdf_urls.append(nxt)
                            elif len(queue) < MAX_QUEUE_SIZE:
                                queue.append(nxt)

                    if page_data is not None:
                        self._emit_progress({
                            "visited_count": len(self.visited),
                            "scraped_count": len(self.scraped_pages),
                            "queue_remaining": len(queue),
                            "discovered_total": len(self.visited) + len(queue),
                            "pdfs_discovered": len(self.pdf_urls),
                            "event": ("info", f"Scraped [{len(self.scraped_pages)}/{self.max_pages}] {title[:70]}"),
                        })
                        await self._emit_page(page_data)
                except Exception as e:
                    err_msg = f"{type(e).__name__}: {e}" if str(e) else type(e).__name__
                    self.errors.append({"url": norm_url, "error": f"httpx: {err_msg}"})
                    hint = ""
                    if isinstance(e, httpx.ConnectTimeout):
                        hint = " (campus server did not respond from Render IP)"
                    self._emit_progress({
                        "errors_count": len(self.errors),
                        "event": ("warn", f"HTTP error on {norm_url}: {err_msg}{hint}"),
                    })

                delay_sec = getattr(self, "delay", getattr(settings, "SCRAPER_DELAY", 1.0))
                if delay_sec > 0:
                    await asyncio.sleep(delay_sec)
        finally:
            await client.aclose()

        logger.info(f"httpx fallback crawl finished: {len(self.scraped_pages)} pages, {len(self.pdf_urls)} PDFs")
        return self.scraped_pages

    # ── Private helpers ──────────────────────────────────

    def _extract_page_data(self, result, url: str) -> Optional[Dict]:
        """
        Build a structured page dict from a Crawl4AI result.

        Strategy:
          1. Try Trafilatura on raw HTML (best boilerplate removal).
          2. Fall back to Crawl4AI's extracted markdown.
          3. Fall back to Crawl4AI's extracted text.
          4. If nothing is usable, return None.
        """
        raw_html    = getattr(result, "html", "") or ""
        c4ai_md     = ""
        c4ai_text   = ""

        # Crawl4AI ≥ 0.4 exposes result.markdown as an object
        md_obj = getattr(result, "markdown", None)
        if md_obj is not None:
            if hasattr(md_obj, "raw_markdown"):
                c4ai_md = md_obj.raw_markdown or ""
            elif hasattr(md_obj, "fit_markdown"):
                c4ai_md = md_obj.fit_markdown or ""
            elif isinstance(md_obj, str):
                c4ai_md = md_obj

        c4ai_text = getattr(result, "cleaned_html", "") or getattr(result, "text", "") or ""

        # Extract title (Crawl4AI metadata > <title> regex on HTML)
        title = ""
        meta = getattr(result, "metadata", None)
        if meta:
            title = getattr(meta, "title", "") or (meta.get("title", "") if isinstance(meta, dict) else "")
        if not title and raw_html:
            m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
            if m:
                title = re.sub(r"\s+", " ", m.group(1)).strip()
        if not title:
            title = url

        # ── Content selection with fallback chain ─────────
        text: Optional[str] = None

        # 1. Trafilatura on raw HTML
        if raw_html:
            text = _trafilatura_extract(raw_html)

        # 2. Crawl4AI markdown (already clean)
        if not text and c4ai_md and len(c4ai_md.strip()) >= MIN_TEXT_LENGTH:
            text = c4ai_md.strip()

        # 3. Crawl4AI plain text
        if not text and c4ai_text and len(c4ai_text.strip()) >= MIN_TEXT_LENGTH:
            text = c4ai_text.strip()

        if not text:
            logger.debug(f"No usable content extracted from {url}")
            return None

        # ── Soft-404 detection (Joomla returns HTTP 200 for missing pages) ──
        title_lower = title.lower()
        text_lower  = text.lower()[:300]
        SOFT_404_SIGNALS = [
            "404", "page not found", "error: 404", "not found",
            "the page you requested", "no page found",
        ]
        if any(sig in title_lower for sig in SOFT_404_SIGNALS) or \
           (any(sig in text_lower for sig in SOFT_404_SIGNALS) and len(text) < 500):
            logger.debug(f"Soft-404 skipped: {url} (title='{title[:60]}')")
            return None

        return {
            "url":      url,
            "title":    title,
            "text":     text,
            "markdown": c4ai_md or text,   # preferred for RAG
            "crawled_at": datetime.now(timezone.utc).isoformat(),
        }

    def _extract_links(self, result, current_url: str) -> List[str]:
        """
        Extract and normalise internal links from a Crawl4AI result.

        Uses result.links["internal"] when available (browser-rendered DOM traversal);
        falls back to regex on raw HTML only if the rendered link list is empty.
        """
        found: List[str] = []

        # ── Primary: browser-rendered links (Crawl4AI) ───
        links_dict = getattr(result, "links", {}) or {}
        internal_links = links_dict.get("internal", [])

        for link_obj in internal_links:
            href = ""
            if isinstance(link_obj, dict):
                href = link_obj.get("href", "")
            elif isinstance(link_obj, str):
                href = link_obj

            if not href:
                continue

            abs_url  = urljoin(current_url, href)
            norm_url = _normalize_url(abs_url)

            if not _is_allowed_domain(norm_url):
                continue
            if _should_skip(norm_url):
                continue

            # PDFs discovered in links → add to pdf_urls
            if _is_pdf(norm_url):
                if norm_url not in self.pdf_urls:
                    self.pdf_urls.append(norm_url)
                    logger.info(f"PDF discovered: {norm_url}")
                continue

            found.append(norm_url)

        # ── Fallback: regex on raw HTML (when rendered link list is empty) ─
        if not found:
            raw_html = getattr(result, "html", "") or ""
            if raw_html:
                for m in re.finditer(r'href=["\']([^"\']+)["\']', raw_html):
                    href    = m.group(1)
                    abs_url = urljoin(current_url, href)
                    norm    = _normalize_url(abs_url)

                    if not _is_allowed_domain(norm):
                        continue
                    if _should_skip(norm):
                        continue
                    if _is_pdf(norm):
                        if norm not in self.pdf_urls:
                            self.pdf_urls.append(norm)
                            logger.info(f"PDF discovered (fallback): {norm}")
                        continue
                    found.append(norm)

        return found
