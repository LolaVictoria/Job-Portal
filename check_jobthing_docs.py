import requests

base = "https://jobthing.nl"
paths = ["/llms.txt", "/api/llms.txt", "/robots.txt", "/sitemap.xml"]

for path in paths:
    try:
        response = requests.get(base + path, timeout=15)
        print("\nPath:", path)
        print("Status:", response.status_code)
        print("Content-Type:", response.headers.get("content-type", "unknown"))
        print(response.text[:300].replace("\n", " "))
    except requests.RequestException as error:
        print("\nPath:", path)
        print("Error:", error)
