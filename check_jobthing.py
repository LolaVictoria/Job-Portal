import re
import requests

url = "https://jobthing.nl/"
response = requests.get(url, timeout=20)
html = response.text

print("Status:", response.status_code)
print("HTML length:", len(html))

scripts = re.findall(r'<script[^>]+src=["\']([^"\']+)', html, re.I)
print("\nJavaScript files:")
for script in scripts[:15]:
    print(script)
if not scripts:
    print("None found")

references = sorted(set(re.findall(
    r'.{0,60}(?:graphql|api|jobs\.json|rss|feed).{0,80}',
    html,
    re.I
)))

print("\nPossible data references:")
for reference in references[:15]:
    print(reference.strip())
if not references:
    print("None found")
