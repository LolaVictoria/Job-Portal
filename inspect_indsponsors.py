import re
import requests

html = requests.get("https://indsponsors.nl/", timeout=20).text

matches = sorted(set(
    match.group(0)
    for match in re.finditer(r'.{0,100}api/.{0,150}', html, re.I)
))

for item in matches[:15]:
    print(item)
    print("---")

if not matches:
    print("No API references found.")
