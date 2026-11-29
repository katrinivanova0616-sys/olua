# Builds the read-only mirror of the reels tracker from the live Netlify site.
import json, os, re, urllib.request

SRC = "https://olga-reels-tracker.netlify.app"

def get(path):
    with urllib.request.urlopen(SRC + path, timeout=60) as r:
        return r.read()

state = json.loads(get("/api/state"))

# Copies Kati counts as posted although ARA marked them failed (22 Nov 2026).
FORCED = "scripts/forced_published.json"
if os.path.exists(FORCED):
    import datetime as _dt
    forced = set(json.load(open(FORCED, encoding="utf-8")).get("ids", []))
    msk = _dt.timezone(_dt.timedelta(hours=3))
    for r in state.get("reels", {}).values():
        items = r.get("items") or []
        hit = False
        for x in items:
            if x.get("id") in forced:
                x["s"], x["err"], hit = "published", "", True
        if hit:
            pub = sorted((x for x in items if x.get("s") == "published" and x.get("t")), key=lambda x: x["t"])
            days = [_dt.datetime.fromisoformat(x["t"].replace("Z", "+00:00")).astimezone(msk).strftime("%Y-%m-%d") for x in pub][:10]
            r["posts"] = days + [""] * (10 - len(days))
# Reels beyond the 30 slots of the Netlify tracker (r31+): their copies live in
# meta.unmatched on Netlify; here they get their own rows.
EXTRA = "scripts/extra_reels.json"
if os.path.exists(EXTRA):
    import datetime as _dt
    msk = _dt.timezone(_dt.timedelta(hours=3))
    extra = json.load(open(EXTRA, encoding="utf-8"))
    meta = state.setdefault("meta", {})
    un = meta.get("unmatched") or []
    for rid, cfg in extra.items():
        want = set(cfg.get("ids", []))
        items = [x for x in un if x.get("id") in want]
        un = [x for x in un if x.get("id") not in want]
        pub = sorted((x for x in items if x.get("s") == "published" and x.get("t")), key=lambda x: x["t"])
        days = [_dt.datetime.fromisoformat(x["t"].replace("Z", "+00:00")).astimezone(msk).strftime("%Y-%m-%d") for x in pub][:10]
        state.setdefault("reels", {})[rid] = {
            "n": cfg.get("n"), "title": cfg.get("title", ""), "dur": cfg.get("dur"),
            "ready": bool(cfg.get("ready") or items), "auto": True, "items": items,
            "posts": days + [""] * (10 - len(days)),
        }
    meta["unmatched"] = un
with open("state.json", "w", encoding="utf-8") as f:
    json.dump(state, f, ensure_ascii=False)

os.makedirs("thumbs", exist_ok=True)
ids = [x["id"] for r in state.get("reels", {}).values() for x in r.get("items", []) if x.get("th")]
ids += [x["id"] for x in (state.get("meta") or {}).get("unmatched", []) if x.get("th")]
for i in ids:
    if not re.fullmatch(r"[0-9a-f-]{8,64}", i):
        continue
    p = f"thumbs/{i}.jpg"
    if os.path.exists(p):
        continue
    try:
        data = get("/api/thumb/" + i)
        if data[:2] == b"\xff\xd8":
            open(p, "wb").write(data)
    except Exception as e:
        print("thumb failed", i, e)

html = open(os.environ["SRC_HTML"], encoding="utf-8").read() if os.environ.get("SRC_HTML") else get("/").decode("utf-8")
# (old string, new string, required)
subs = [
    ("const API='/api/state';", "const API='state.json';", True),
    ("im.src='/api/thumb/'+encodeURIComponent(x.id);", "im.src='thumbs/'+encodeURIComponent(x.id)+'.jpg';", False),
    ("const TH=id=>'/api/thumb/'+encodeURIComponent(id);", "const TH=id=>'thumbs/'+encodeURIComponent(id)+'.jpg';", False),
    ("canWrite=true; loaded=true;", "canWrite=false; loaded=true;", True),
    ("</style>\n</head>", "</style>\n<link rel=\"stylesheet\" href=\"glass-apple.css\">\n<link rel=\"stylesheet\" href=\"extras.css\">\n<script src=\"extras.js\" defer></script>\n</head>", True),
    ("const TOTAL=30, PER=10, GOAL=300,", "const TOTAL=60, PER=10, GOAL=600,", True),
    ("<small>/300</small>", "<small>/600</small>", False),
    ("<small>/30</small>", "<small>/60</small>", False),
    ('content="#F4EEF8"', 'content="#E8EDF5"', False),
    ('content="#07060D"', 'content="#05070D"', False),
    ("body.appendChild(row); box.appendChild(body);", "body.appendChild(row);} box.appendChild(body);", False),
    ("const row=el('div','btnrow'); const e=el('button','pill','Изменить');", "if(canWrite){const row=el('div','btnrow'); const e=el('button','pill','Изменить');", False),
]
# Cache-busting: a new ?v= whenever the theme/feature files change, so phones don't keep stale copies.
import hashlib
_h = hashlib.md5()
for _f in ("glass-apple.css", "extras.css", "extras.js"):
    try:
        _h.update(open(_f, "rb").read())
    except OSError:
        pass
VER = _h.hexdigest()[:8]
subs = [(a, b.replace('glass-apple.css"', f'glass-apple.css?v={VER}"').replace('extras.css"', f'extras.css?v={VER}"').replace('extras.js"', f'extras.js?v={VER}"'), r) for a, b, r in subs]
for a, b, req in subs:
    if a not in html:
        if req:
            raise SystemExit("page changed, missing: " + a)
        continue
    html = html.replace(a, b)
if "/api/thumb/" in html:
    raise SystemExit("thumb url not rewritten")

# App icon and manifest for "add to home screen".
src_dir = os.environ.get("SRC_DIR")
for name in ("icon.png", "icon-512.png", "manifest.webmanifest"):
    try:
        data = open(os.path.join(src_dir, name), "rb").read() if src_dir else get("/" + name)
        open(name, "wb").write(data)
    except Exception as e:
        print("asset failed", name, e)
open("index.html", "w", encoding="utf-8").write(html)
print("ok", len(ids), "thumbs")
