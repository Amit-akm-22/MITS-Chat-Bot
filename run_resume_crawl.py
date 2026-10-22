"""
Direct page-by-page ingestion for remaining URLs.
Calls each page individually so none get skipped.
"""
import asyncio
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    handlers=[
        logging.FileHandler("/app/dept_crawl.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("dept_crawl")

REMAINING_URLS = [
    "https://web.mitsgwalior.in/training-internship/prominent-alumni",
    "https://web.mitsgwalior.in/all-events",
    "https://web.mitsgwalior.in/new-sport-page/new-sport-landing-page",
    "https://web.mitsgwalior.in/national-international-commemorative-days-events",
    "https://web.mitsgwalior.in/nptel-local-chapter",
    "https://web.mitsgwalior.in/training-internship/internship-policy",
    "https://web.mitsgwalior.in/training-internship/placement-records",
    "https://web.mitsgwalior.in/gallery/video-gallery",
    "https://web.mitsgwalior.in/training-internship/leading-recruiters",
    "https://web.mitsgwalior.in/nirf-national-institutional-ranking-framework",
    "https://web.mitsgwalior.in/conference",
    "https://web.mitsgwalior.in/all-scholarship",
    "https://web.mitsgwalior.in/frequently-asked-questions-faqs",
    "https://web.mitsgwalior.in/administration/account-officer",
    "https://web.mitsgwalior.in/download",
    "https://web.mitsgwalior.in/training-internship/about-training-internship",
    "https://web.mitsgwalior.in/infromative-videos",
    "https://web.mitsgwalior.in/all-tenders",
    "https://web.mitsgwalior.in/training-internship/contact-person",
    "https://web.mitsgwalior.in/rti",
    "https://web.mitsgwalior.in/ict-digital-initiatives-by-mhrd",
    "https://web.mitsgwalior.in/epfo-details-form-5a",
    "https://web.mitsgwalior.in/academics/quality-initiatives/nptel-local-chapter",
]


async def run():
    from app.models.database import async_session
    from app.services.ingestion_pipeline import crawl_and_ingest

    total_chunks = 0
    done = 0

    for url in REMAINING_URLS:
        logger.info(f"[{done+1}/{len(REMAINING_URLS)}] Crawling: {url}")
        try:
            async with async_session() as db:
                result = await crawl_and_ingest(
                    db,
                    max_pages=1,
                    seed_urls=[url]
                )
            chunks = result.get('chunks_indexed', 0)
            total_chunks += chunks
            done += 1
            logger.info(f"  -> Done: {chunks} chunks (total so far: {total_chunks})")
        except Exception as e:
            logger.error(f"  -> Failed: {e}")
        await asyncio.sleep(2)

    logger.info(f"ALL DONE. Processed {done}/{len(REMAINING_URLS)} pages, {total_chunks} total chunks added.")


asyncio.run(run())
