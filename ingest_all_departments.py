import asyncio
import logging
import sys

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
logger = logging.getLogger("all_departments_ingest")

DEPARTMENTS = [
    "/app/data/documents/Academic/School&Centre/electrical_department",
    "/app/data/documents/Academic/School&Centre/computer_science_department",
    "/app/data/documents/Academic/School&Centre/civil_department",
    "/app/data/documents/Academic/School&Centre/mechanical_department",
    "/app/data/documents/Academic/School&Centre/computer_science_and_design_department",
    "/app/data/documents/Academic/School&Centre/information_technology_department",
    "/app/data/documents/Academic/School&Centre/electronics_department",
    "/app/data/documents/Academic/School&Centre/electronics_and_telecommunication_department",
    "/app/data/documents/Academic/School&Centre/artificial_intelligence_department",
    "/app/data/documents/Academic/School&Centre/internet_of_things_department",
    "/app/data/documents/Academic/School&Centre/computer_science_and_technology_department",
    "/app/data/documents/Academic/School&Centre/mathematics_and_computing_department",
    "/app/data/documents/Academic/School&Centre/master_in_computer_applications_department",
    "/app/data/documents/Academic/School&Centre/chemical_engineering_department",
    "/app/data/documents/Academic/School&Centre/architecture_and_planning_department",
    "/app/data/documents/Academic/School&Centre/humanities_and_management_department",
    "/app/data/documents/Academic/School&Centre/applied_mathematics_department",
    "/app/data/documents/Academic/Courses",
]

async def run():
    sys.path.insert(0, "/app")
    from app.models.database import async_session
    from app.services.ingestion_pipeline import ingest_local_documents

    total_files = 0
    total_chunks = 0
    total_skipped = 0

    for dept_dir in DEPARTMENTS:
        logger.info(f"{'='*60}")
        logger.info(f"Scanning: {dept_dir}")
        try:
            async with async_session() as db:
                result = await ingest_local_documents(db, directory=dept_dir)
            files = result.get('files_ingested', 0)
            chunks = result.get('chunks_indexed', 0)
            skipped = result.get('files_skipped', 0)
            total_files += files
            total_chunks += chunks
            total_skipped += skipped
            logger.info(f"  Ingested {files} files | {chunks} chunks | Skipped {skipped} duplicates")
        except Exception as e:
            logger.error(f"  Failed to ingest {dept_dir}: {e}")

    logger.info(f"{'='*60}")
    logger.info(f"ALL DONE - Total: {total_files} files ingested, {total_chunks} chunks indexed, {total_skipped} skipped.")

if __name__ == "__main__":
    asyncio.run(run())
