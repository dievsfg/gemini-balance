#!/usr/bin/env python3
"""Merge Gemini keys from a file (one per line) into the running service.

usage: import_keys.py SECRETS_DIR   (reads keys.txt and admin.txt)
Prints counts only.
"""
import base64, http.cookiejar, json, pathlib, re, sys, urllib.parse, urllib.request

d = pathlib.Path(sys.argv[1]).expanduser()
info = (d / "admin.txt").read_text().splitlines()
field = lambda name: next(l.split(": ", 1)[1] for l in info if l.startswith(name + ": "))
origin = info[0]
keys = re.findall(r"AIza[0-9A-Za-z_\-]{35}|AQ\.[0-9A-Za-z_\-]{30,80}", (d / "keys.txt").read_text())
if not keys:
    sys.exit("no Gemini keys found in keys.txt")
jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
basic = "Basic " + base64.b64encode(f"{field('nginx user')}:{field('nginx password')}".encode()).decode()
opener.addheaders = [("Authorization", basic), ("User-Agent", "gb-import")]
opener.open(origin + "/auth", urllib.parse.urlencode({"password": field("app password")}).encode())
config = json.load(opener.open(origin + "/api/config"))
before = len(config["API_KEYS"])
body = json.dumps({"API_KEYS": config["API_KEYS"] + list(dict.fromkeys(keys))}).encode()
request = urllib.request.Request(origin + "/api/config", body, {"Content-Type": "application/json"}, method="PUT")
after = json.load(opener.open(request))["API_KEYS"]
opener.open(urllib.request.Request(origin + "/api/security/logout", b"", method="POST"))
print(f"keys in file: {len(set(keys))} | configured before: {before} | after: {len(after)}")
