"""
Resume crawl - only crawl URLs from all_missing_links.json that are NOT already in the DB.
"""
import json

ALREADY_DONE = set([
    "golden_knowledge_md",
    "http://moodle.mitsgwalior.in",
    "https://alumni.mitsgwalior.in",
    "https://web.mitsgwalior.in",
    "https://web.mitsgwalior.in/about-institute/about-mits",
    "https://web.mitsgwalior.in/about-institute/accreditation",
    "https://web.mitsgwalior.in/about-institute/aicte-approvals-mandatory-disclosure",
    "https://web.mitsgwalior.in/about-institute/code-of-conduct-for-stakeholders",
    "https://web.mitsgwalior.in/about-institute/duties-and-responsibilities",
    "https://web.mitsgwalior.in/about-institute/policies",
    "https://web.mitsgwalior.in/about-institute/service-rules",
    "https://web.mitsgwalior.in/about-institute/the-scindia-engineeing-college-society",
    "https://web.mitsgwalior.in/about-institute/ugc-public-self-disclosure",
    "https://web.mitsgwalior.in/about-institute/vice-chancellor-message",
    "https://web.mitsgwalior.in/about-institute/vision-mission",
    "https://web.mitsgwalior.in/academic/faculty-coordinator-list-july-dec-2024",
    "https://web.mitsgwalior.in/academics/academic-calendar",
    "https://web.mitsgwalior.in/academics/courses",
    "https://web.mitsgwalior.in/academics/courses/ph-d",
    "https://web.mitsgwalior.in/academics/courses/post-graduate",
    "https://web.mitsgwalior.in/academics/courses/under-graduate",
    "https://web.mitsgwalior.in/academics/departments/centre-of-artificial-intelligence",
    "https://web.mitsgwalior.in/academics/departments/chemical-engineering",
    "https://web.mitsgwalior.in/academics/departments/civil-engineering",
    "https://web.mitsgwalior.in/academics/departments/computer-science-business-system",
    "https://web.mitsgwalior.in/academics/departments/electrical-engineering",
    "https://web.mitsgwalior.in/academics/departments/humanities",
    "https://web.mitsgwalior.in/academics/departments/information-technology",
    "https://web.mitsgwalior.in/academics/departments/internet-of-things-ee",
    "https://web.mitsgwalior.in/academics/departments/mechanical-engineering",
    "https://web.mitsgwalior.in/academics/departments/school-of-applied-mathematics",
    "https://web.mitsgwalior.in/academics/departments/school-of-architecture",
    "https://web.mitsgwalior.in/academics/departments/school-of-computer-science-engineering/computer-science-engineering",
    "https://web.mitsgwalior.in/academics/departments/school-of-computer-science-engineering/school-of-computer-science-and-design",
    "https://web.mitsgwalior.in/academics/departments/school-of-electronics-engineering/electronics-and-telecommunications-engineering",
    "https://web.mitsgwalior.in/academics/departments/school-of-electronics-engineering/electronics-engineering",
    "https://web.mitsgwalior.in/academics/departments/school-of-engineering-mathematics-computing/engineering-mathematics-computing",
    "https://web.mitsgwalior.in/academics/departments/school-of-engineering-mathematics-computing/school-of-masters-in-computer-applications",
    "https://web.mitsgwalior.in/academics/ordinances",
    "https://web.mitsgwalior.in/academics/quality-initiatives/mentor-mentee-scheme",
    "https://web.mitsgwalior.in/academics/quality-initiatives/mits-moocs",
    "https://web.mitsgwalior.in/administration/academic-advisory-cell",
    "https://web.mitsgwalior.in/administration/academic-council",
    "https://web.mitsgwalior.in/administration/academic-leadership",
    "https://web.mitsgwalior.in/administration/chancellor",
    "https://web.mitsgwalior.in/administration/controller-of-examination-new/coe-mits-du",
    "https://web.mitsgwalior.in/administration/controller-of-examination-new/coe-rgpv",
    "https://web.mitsgwalior.in/administration/deans",
    "https://web.mitsgwalior.in/administration/director",
    "https://web.mitsgwalior.in/administration/executivecouncil",
    "https://web.mitsgwalior.in/administration/finance-committee",
    "https://web.mitsgwalior.in/administration/internal-complaint-committee",
    "https://web.mitsgwalior.in/administration/iqac-m",
    "https://web.mitsgwalior.in/administration/ombudsperson",
    "https://web.mitsgwalior.in/administration/pro-chancellor",
    "https://web.mitsgwalior.in/administration/pro-vice-chancellor",
    "https://web.mitsgwalior.in/administration/registrar",
    "https://web.mitsgwalior.in/administration/research-advisory-cell",
    "https://web.mitsgwalior.in/administration/sc-st-cell",
    "https://web.mitsgwalior.in/admission/contact",
    "https://web.mitsgwalior.in/admission/faqs",
    "https://web.mitsgwalior.in/admission/fee-structure",
    "https://web.mitsgwalior.in/admission/nri-admission",
    "https://web.mitsgwalior.in/admission/pg-admissions",
    "https://web.mitsgwalior.in/admission/ph-d-admission",
    "https://web.mitsgwalior.in/admission/post-doctoral-fellowship-pdf",
    "https://web.mitsgwalior.in/admission/ug-admissions",
    "https://web.mitsgwalior.in/all-tenders/enquiry-for-quotations-for-water-cooler",
    "https://web.mitsgwalior.in/grievance-cell",
    "https://web.mitsgwalior.in/index.php/contact-us",
    "https://web.mitsgwalior.in/index.php/notifications",
    "https://web.mitsgwalior.in/index.php/recruitment",
    "https://web.mitsgwalior.in/innovation-research/mous-collaborations",
    "https://web.mitsgwalior.in/innovation-research/plagiarism-policy",
    "https://web.mitsgwalior.in/innovation-research/research-committee",
    "https://web.mitsgwalior.in/innovation-research/startup-cell",
    "https://web.mitsgwalior.in/life-at-mits/anti-ragging-cell",
    "https://web.mitsgwalior.in/life-at-mits/central-facilities/guest-house",
    "https://web.mitsgwalior.in/life-at-mits/central-facilities/gymnesium",
    "https://web.mitsgwalior.in/life-at-mits/central-facilities/library",
    "https://web.mitsgwalior.in/life-at-mits/central-facilities/medical-dispensary",
    "https://web.mitsgwalior.in/life-at-mits/central-facilities/s-e-activities",
    "https://web.mitsgwalior.in/life-at-mits/central-facilities/workshop",
    "https://web.mitsgwalior.in/life-at-mits/equal-opportunity-facilitation-cell-eofc",
    "https://web.mitsgwalior.in/life-at-mits/facilities-for-differently-abled",
    "https://web.mitsgwalior.in/life-at-mits/hostels",
    "https://web.mitsgwalior.in/life-at-mits/internal-complaint-committee-icc",
    "https://web.mitsgwalior.in/life-at-mits/socio-economically-disadvantaged-groups-cell-sedg",
    "https://web.mitsgwalior.in/life-at-mits/student-activities/commemorative-days",
    "https://web.mitsgwalior.in/life-at-mits/student-activities/ncc",
    "https://web.mitsgwalior.in/life-at-mits/student-activities/sce",
    "https://web.mitsgwalior.in/life-at-mits/student-activities/societies-clubs",
    "https://web.mitsgwalior.in/life-at-mits/student-activities/student-advisory-cell",
    "https://web.mitsgwalior.in/life-at-mits/students-grievances-counselling/counselling-cell",
    "https://web.mitsgwalior.in/life-at-mits/students-grievances-counselling/grievance-ragging",
    "https://web.mitsgwalior.in/life-at-mits/students-grievances-counselling/ombudsperson",
    "https://web.mitsgwalior.in/life-at-mits/students-grievances-counselling/proctor",
    "https://web.mitsgwalior.in/life-at-mits/students-grievances-counselling/spoc-list",
    "https://web.mitsgwalior.in/life-at-mits/students-grievances-counselling/student-grievance-redressal-committee-sgrc",
    "https://web.mitsgwalior.in/screen-reader",
])

# Load the 133 targeted side links
with open('/app/all_missing_links.json') as f:
    all_links = json.load(f)['seed_urls']

# Find which ones are NOT already in DB
remaining = [url for url in all_links if url not in ALREADY_DONE]
print(f"Total side links: {len(all_links)}")
print(f"Already in DB: {len(all_links) - len(remaining)}")
print(f"Remaining to crawl: {len(remaining)}")

# Save remaining to a new file for the crawler
with open('/app/dept_urls.json', 'w') as f:
    json.dump({"seed_urls": remaining}, f, indent=2)

print("Saved remaining URLs to /app/dept_urls.json")
for url in remaining:
    print(f"  - {url}")
