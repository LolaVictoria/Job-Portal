import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

url = "https://indsponsors.nl/"
html = requests.get(url, timeout=20).text
soup = BeautifulSoup(html, "html.parser")

print("Page title:", soup.title.get_text(strip=True) if soup.title else "None")
print("\nLinks:")
for link in soup.find_all("a", href=True):
    href = urljoin(url, link["href"])
    text = link.get_text(" ", strip=True)
    if text or "/jobs" in href.lower() or "sponsor" in href.lower():
        print(f"{text[:70]} -> {href}")
