import json
import requests
import warnings
from bs4 import BeautifulSoup
from urllib.parse import urljoin
warnings.filterwarnings("ignore", message="Unverified HTTPS request")

DEPARTMENTS = [
    "centre-of-artificial-intelligence",
    "chemical-engineering",
    "civil-engineering",
    "computer-science-business-system",
    "electrical-engineering",
    "humanities",
    "information-technology",
    "internet-of-things-ee",
    "mechanical-engineering",
    "school-of-applied-mathematics",
    "school-of-architecture",
    "school-of-computer-science-engineering/computer-science-engineering",
    "school-of-computer-science-engineering/school-of-computer-science-and-design",
    "school-of-electronics-engineering/electronics-and-telecommunications-engineering",
    "school-of-electronics-engineering/electronics-engineering",
    "school-of-engineering-mathematics-computing/engineering-mathematics-computing",
    "school-of-engineering-mathematics-computing/school-of-masters-in-computer-applications",
]

BASE_URL = "https://web.mitsgwalior.in/academics/departments/"

all_links = set()

for dept in DEPARTMENTS:
    dept_url = BASE_URL + dept
    try:
        resp = requests.get(dept_url, verify=False, timeout=10)
        soup = BeautifulSoup(resp.text, 'html.parser')
        
        # MITS Joomla sidebars usually use ul class="nav menu"
        navs = soup.find_all('ul', class_='nav menu')
        if not navs:
            navs = soup.find_all('ul', class_='menu')
            
        for nav in navs:
            for a in nav.find_all('a', href=True):
                full_url = urljoin(dept_url, a['href'])
                if "web.mitsgwalior.in" in full_url and "#" not in full_url:
                    all_links.add(full_url)
        print(f"Extracted links for {dept}")
    except Exception as e:
        print(f"Failed to fetch {dept}: {e}")

print(f"Total unique side links extracted: {len(all_links)}")

with open("all_missing_links.json", "w") as f:
    json.dump({"seed_urls": list(all_links)}, f, indent=2)
print("Saved to all_missing_links.json")
