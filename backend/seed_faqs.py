import asyncio
import logging
from sqlalchemy import select, delete
from app.models.database import async_session, FAQEntry

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("seed_faqs")

FEE_ANSWER = """### Official B.Tech Fee Structure — MITS Gwalior

The official fee structure for the B.Tech Programme (all branches) at Madhav Institute of Technology & Science (MITS), Gwalior is available for multiple admission years. Please refer to the specific notice relevant to your admission year:

- **Admission Year 2026-27:**
  📥 **Download PDF:** [Fee Structure for B.Tech Programme 2026-27 (PDF)](https://web.mitsgwalior.in/images/fee%20structure/2026%20admitted/1Notice%20No.%2092%20Dated%2024.06.2026%20-%20Fee%20Structure%20for%20B.%20Tech%20Programme-Admission%20Year%202026-2027.pdf) *(Notice No. 92 Dated 24.06.2026)*

- **Admission Year 2025-26:**
  📥 **Download PDF:** [B.Tech Fee Structure 2025-26 (PDF)](https://web.mitsgwalior.in/images/fee%20structure/2025%20admitted/Notice%20No.%2030%20Dated%2025.04.2025%20-%20Fee%20Structure%20for%20B.%20Tech.%20Programme%20Admission%20Year%202025-2026.pdf) *(Notice No. 30 Dated 25.04.2025)*

- **Admission Year 2024-25:**
  📥 **Download PDF:** [B.Tech Fee Structure 2024-25 (PDF)](https://web.mitsgwalior.in/images/fee%20structure/2024%20admitted/1.pdf)

- **Admission Year 2023-24:**
  📥 **Download PDF:** [B.Tech Fee Structure 2023-24 (PDF)](https://web.mitsgwalior.in/images/mainmenu/fee_structure/b.tech.pdf)

For specialized categories (NRI/PIO/FN/Gulf Quota/OCI, Tuition Fee Waiver / TFW scheme, or Lateral Entry under NEP-2020), please refer to the official [MITS Fee Structure Portal](https://web.mitsgwalior.in/admission/fee-structure)."""

FAQ_ITEMS = [
    {
        "question": "What is the fee structure for B.Tech at MITS?",
        "answer": FEE_ANSWER,
        "category": "admissions",
        "priority": 100,
    },
    {
        "question": "fee structure for B.Tech",
        "answer": FEE_ANSWER,
        "category": "admissions",
        "priority": 95,
    },
    {
        "question": "fee structure for btech",
        "answer": FEE_ANSWER,
        "category": "admissions",
        "priority": 95,
    },
    {
        "question": "What is the B.Tech fee structure at MITS Gwalior?",
        "answer": FEE_ANSWER,
        "category": "admissions",
        "priority": 95,
    },
]

async def seed_faqs():
    async with async_session() as db:
        logger.info("Seeding curated FAQs...")
        for item in FAQ_ITEMS:
            # Check if exists
            res = await db.execute(select(FAQEntry).where(FAQEntry.question == item["question"]))
            existing = res.scalar_one_or_none()
            if existing:
                existing.answer = item["answer"]
                existing.priority = item["priority"]
                existing.is_active = True
            else:
                faq = FAQEntry(
                    question=item["question"],
                    answer=item["answer"],
                    category=item["category"],
                    priority=item["priority"],
                    is_active=True,
                )
                db.add(faq)
        await db.commit()
        logger.info(f"Successfully seeded {len(FAQ_ITEMS)} FAQs!")

if __name__ == "__main__":
    asyncio.run(seed_faqs())
