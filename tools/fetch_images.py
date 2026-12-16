"""Download artist photos (Apple Music artist page og:image) and release cover art (iTunes API) into assets/img/.

usage: python tools/fetch_images.py <out_dir> <slug> <apple artist id> [release title ...]   (one artist)
       python tools/fetch_images.py <out_dir>   (the built-in list)
"""
import json, os, re, sys, urllib.request

UA = {"User-Agent": "Mozilla/5.0"}
# slug: (apple artist id, [release titles to grab cover art for])
ARTISTS = {
    "zxc": (1154125834, ["YIPPIE", "SICK AND SCARY", "larp"]),
    "neverstray": (1697317265, ["Tap that"]),
    "mishmob": (1552571351, []),
    "10kmoss": (1504526130, ["WEEZY", "DAYS BEFORE"]),
    "katozai": (1510169653, []),
    "bronclair": (1540974354, []),
    "wxvyjackson": (1525480570, []),
    "twentythree": (1814215493, ["Queen St", "6ix Pop", "Turn Up"]),
    "stopthis": (1562938453, ["ALL DAY", "BAD HABITS"]),
    "caspertng": (1221018726, ["The Market"]),
    "100bandplan": (1722403304, []),
}
EXTRA = {"22sicko_2tired": "2 Tired", "mishmob_ucanlaugh": "U Can Laugh"}  # releases on other artist ids
EXTRA_IDS = {"22sicko_2tired": 6843506260, "mishmob_ucanlaugh": 6819717718}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()


def save(url, path):
    data = get(url)
    open(path, "wb").write(data)
    print(f"  {os.path.basename(path)}  {len(data)//1024} KB")


def big(art_url):  # iTunes artwork URLs encode their size; ask for 1400px
    return re.sub(r"/\d+x\d+bb\.", "/1400x1400bb.", art_url)


def albums(artist_id):
    r = json.loads(get(f"https://itunes.apple.com/lookup?id={artist_id}&entity=album&country=ca&limit=200"))
    return [a for a in r["results"] if a.get("wrapperType") == "collection"]


def main(out):
    os.makedirs(out, exist_ok=True)
    for slug, (aid, releases) in ARTISTS.items():
        print(slug)
        try:  # artist photo
            page = get(f"https://music.apple.com/ca/artist/{aid}").decode("utf-8", "ignore")
            m = re.search(r'<meta property="og:image" content="([^"]+)"', page)
            if m and "AppleMusic" not in m.group(1):
                save(re.sub(r"/\d+x\d+\w*\.(jpg|png)", "/1400x1400bb.jpg", m.group(1)), f"{out}/{slug}_artist.jpg")
            else:
                print("  no artist photo")
        except Exception as e:
            print("  artist photo failed:", e)
        albs = albums(aid)
        print("  releases:", ", ".join(a["collectionName"] for a in albs[:12]))
        for want in releases:
            hit = next((a for a in albs if a["collectionName"].lower().startswith(want.lower())), None)
            if hit:
                save(big(hit["artworkUrl100"]), f"{out}/{slug}_{re.sub(r'[^a-z0-9]', '', want.lower())}.jpg")
            else:
                print("  missing release:", want)
    for slug, want in EXTRA.items():
        hit = next((a for a in albums(EXTRA_IDS[slug]) if a["collectionName"].lower().startswith(want.lower())), None)
        print(slug); save(big(hit["artworkUrl100"]), f"{out}/{slug}.jpg") if hit else print("  missing")


if __name__ == "__main__":
    if len(sys.argv) > 3:
        ARTISTS, EXTRA = {sys.argv[2]: (int(sys.argv[3]), sys.argv[4:])}, {}
    main(sys.argv[1])
