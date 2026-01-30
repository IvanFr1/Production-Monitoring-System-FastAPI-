import requests

url = "http://10.33.44.153/sec/?pt=16"
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0"
}

response = requests.get(url, headers=headers)
print(response.text)