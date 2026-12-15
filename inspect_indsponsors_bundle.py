import requests
import re

url = "https://indsponsors.nl/assets/index-Bbku0FmR.js"
response = requests.get(url, timeout=20)

print("Status:", response.status_code)
print("Bundle size:", len(response.text))

patterns = r'https?[^"\']+|/api/[A-Za-z0-9_/?=&.-]+|graphql|supabase|jobs'

matches = sorted(set(re.findall(patterns, response.text, re.I)))

print("\nPotential data/API references:")
for match in matches[:40]:
    print(match[:200])
