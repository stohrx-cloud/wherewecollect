"""Morning crawl: new releases, collabs, videos and news for every artist in data/artists.json.

usage: python crawl/crawl.py           run the crawl, update data/items.json, suggested.json, resolved.json, status.json
       python crawl/crawl.py --check   self-test on sample data, no network
Standard library only. This script never writes artists.json, queue.json or tips.json (the phone owns those).
"""
import datetime as dt, email.utils, json, os, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = {"User-Agent": "Mozilla/5.0"}
WINDOW = 30      # days: older things are back catalogue, not news
NEWS_CAP = 3     # news items kept per artist per run
FEAT = re.compile(r"[(\[]\s*(?:feat\.?|ft\.?|with)\s+([^)\]]+)[)\]]", re.I)
SPLIT = re.compile(r"\s*(?:,|&|\bx\b|\band\b)\s*", re.I)
ATOM = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def recent(date, today):
    try:
        return (today - dt.date.fromisoformat(date[:10])).days <= WINDOW
    except ValueError:
        return False


def others(names, me):
    """Split credit strings into artist names, dropping the tracked artist."""
    out = []
    for n in names:
        for part in SPLIT.split(n):
            part = part.strip()
            if part and norm(part) not in me and part not in out:
                out.append(part)
    return out


def parse_itunes(artist, results, today):
    """iTunes lookup (entity=song) -> one item per release; a release with anyone else on it is a collab."""
    me = {norm(artist)} | {norm(r["artistName"]) for r in results if r.get("wrapperType") == "artist"}
    groups = {}
    for r in results:
        if r.get("wrapperType") == "track" and r.get("collectionId"):
            groups.setdefault(r["collectionId"], []).append(r)
    items = []
    for cid, tracks in groups.items():
        t = tracks[0]
        date = (t.get("releaseDate") or "")[:10]
        if not recent(date, today):
            continue
        credits = [x["artistName"] for x in tracks]
        for x in tracks:
            credits += FEAT.findall(x.get("trackName") or "")
        guests = others(credits, me)
        name = t.get("collectionName") or t.get("trackName") or ""
        kind = "single" if name.endswith(" - Single") else "EP" if name.endswith(" - EP") else "album"
        clean = FEAT.sub("", re.sub(r" - (Single|EP)$", "", name)).strip()
        owner = t.get("collectionArtistName") or t["artistName"]
        mine = bool(set(map(norm, SPLIT.split(owner))) & me)
        title = f"New {kind}: {clean}" if mine else f"Featured on {clean} by {owner}"
        if mine and guests:
            title += " (with " + ", ".join(guests) + ")"
        items.append({
            "id": f"itunes:{cid}", "artist": artist, "kind": "collab" if guests else "release", "title": title,
            "date": date, "found": today.isoformat(), "summary": "",
            "image": re.sub(r"/\d+x\d+bb\.", "/600x600bb.", t.get("artworkUrl100") or ""),
            "links": [{"label": "Apple Music", "url": t.get("collectionViewUrl") or t.get("trackViewUrl") or ""}],
            "with": guests, "project": clean if kind != "single" else "", "standout": False, "by": "crawl",
            "details": {
                "genre": t.get("primaryGenreName") or "",
                "preview": next((x["previewUrl"] for x in tracks if x.get("previewUrl")), ""),
                "tracks": [{"name": FEAT.sub("", x.get("trackName") or "").strip(),
                            "with": others([x["artistName"]] + FEAT.findall(x.get("trackName") or ""), me)}
                           for x in sorted(tracks, key=lambda x: x.get("trackNumber") or 0)]}})
    return items


def parse_youtube(artist, xml, today):
    items = []
    for e in ET.fromstring(xml).findall("a:entry", ATOM):
        vid, title = e.findtext("yt:videoId", "", ATOM), e.findtext("a:title", "", ATOM)
        date = e.findtext("a:published", "", ATOM)[:10]
        if not vid or not recent(date, today):
            continue
        guests = others(FEAT.findall(title), {norm(artist)})
        items.append({
            "id": f"yt:{vid}", "artist": artist, "kind": "visual", "title": f"New video: {title}", "date": date,
            "found": today.isoformat(), "summary": "", "image": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
            "links": [{"label": "YouTube", "url": f"https://www.youtube.com/watch?v={vid}"}],
            "with": guests, "project": "", "standout": False, "by": "crawl",
            "details": {"description": (e.findtext("{http://search.yahoo.com/mrss/}group/{http://search.yahoo.com/mrss/}description") or "").strip()[:600]}})
    return items


def parse_news(artist, xml, today, seen_titles=()):
    """Google News RSS -> headlines that actually name the artist, one per story, newest first."""
    items, seen = [], set(seen_titles)
    for e in ET.fromstring(xml).iter("item"):
        full, link = e.findtext("title", ""), e.findtext("link", "")
        head, _, outlet = full.rpartition(" - ")
        head = head or full
        try:
            date = email.utils.parsedate_to_datetime(e.findtext("pubDate", "")).date().isoformat()
        except (TypeError, ValueError):
            continue
        key = norm(head)
        if norm(artist) not in key or key in seen or not recent(date, today) or not link.startswith("http"):
            continue
        seen.add(key)
        items.append({
            "id": "news:" + (e.findtext("guid") or link), "artist": artist, "kind": "news", "title": head, "date": date,
            "found": today.isoformat(), "summary": "", "image": "", "links": [{"label": outlet or "Source", "url": link}],
            "with": [], "project": "", "standout": False, "by": "crawl"})
    items.sort(key=lambda i: i["date"], reverse=True)
    return items[:NEWS_CAP]


def apple_id(entry):
    m = re.search(r"(\d{6,})", str(entry.get("apple") or ""))
    if m:
        return int(m.group(1))
    q = urllib.parse.quote(entry["name"])
    hits = json.loads(get(f"https://itunes.apple.com/search?term={q}&entity=musicArtist&country=ca&limit=10"))["results"]
    hit = next((h for h in hits if norm(h["artistName"]) == norm(entry["name"])), None)
    if not hit:
        raise LookupError("not found on Apple Music; add the artist's Apple Music link")
    return hit["artistId"]


def youtube_id(link):
    m = re.search(r"(UC[\w-]{22})", link)
    if m:
        return m.group(1)
    page = get(link if link.startswith("http") else "https://www.youtube.com/" + link.lstrip("/")).decode("utf-8", "ignore")
    m = re.search(r'youtube\.com/channel/(UC[\w-]{22})', page)
    if not m:
        raise LookupError("couldn't read the YouTube channel from that link")
    return m.group(1)


def load(name, default):
    try:
        return json.load(open(os.path.join(ROOT, "data", name), encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(name, data):
    with open(os.path.join(ROOT, "data", name), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def main():
    today = dt.date.today()
    artists = load("artists.json", {"artists": [], "dismissed": []})
    items, suggested, resolved = load("items.json", []), load("suggested.json", []), load("resolved.json", {})
    have = {i["id"]: i for i in items}
    known = {norm(a["name"]) for a in artists["artists"]} | set(map(norm, artists["dismissed"])) | {norm(s["name"]) for s in suggested}
    new, errors = [], []

    def step(artist, what, fn):
        try:
            return fn()
        except Exception as e:  # one source failing must not stop the run
            errors.append(f"{artist}: {what}: {e}")
            return []

    for a in artists["artists"]:
        name, r = a["name"], resolved.setdefault(a["name"], {})
        found = []
        if "apple" not in r:
            step(name, "Apple Music", lambda: r.update(apple=apple_id(a)))
        if "apple" in r:
            url = f"https://itunes.apple.com/lookup?id={r['apple']}&entity=song&limit=200&sort=recent&country=ca"
            found += step(name, "releases", lambda: parse_itunes(name, json.loads(get(url))["results"], today))
        if a.get("youtube") and "youtube" not in r:
            step(name, "YouTube", lambda: r.update(youtube=youtube_id(a["youtube"])))
        if "youtube" in r:
            feed = "https://www.youtube.com/feeds/videos.xml?channel_id=" + r["youtube"]
            found += step(name, "videos", lambda: parse_youtube(name, get(feed), today))
        time.sleep(2)  # Google News rate-limits bursts
        q = urllib.parse.quote(f'"{name}" toronto')
        titles = [norm(i["title"]) for i in items if i["artist"] == name and i["kind"] == "news"]
        found += step(name, "news", lambda: parse_news(
            name, get(f"https://news.google.com/rss/search?q={q}&hl=en-CA&gl=CA&ceid=CA:en"), today, titles))
        for i in found:
            if i["id"] in have:
                if "details" in i and have[i["id"]]["artist"] == name:  # keep track lists and previews current, e.g. when an album gains tracks
                    have[i["id"]]["details"] = i["details"]
                continue
            have[i["id"]] = i
            new.append(i)
            for g in i["with"]:
                if norm(g) not in known:
                    known.add(norm(g))
                    suggested.append({"name": g, "reason": f"{name}: {i['title']}",
                                      "source": i["links"][0]["url"], "found": today.isoformat()})

    save("items.json", items + new)
    save("suggested.json", suggested)
    save("resolved.json", resolved)
    save("status.json", {"ran": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                         "artists": len(artists["artists"]), "new": len(new), "errors": errors})
    print(f"{len(new)} new items, {len(errors)} errors")
    for e in errors:
        print("  " + e)


def check():
    today = dt.date(2026, 12, 16)
    res = [
        {"wrapperType": "artist", "artistName": "10k Moss"},
        {"wrapperType": "track", "artistName": "10k Moss", "trackName": "WEEZY", "collectionName": "WEEZY - Single",
         "collectionId": 1, "releaseDate": "2026-11-20T12:00:00Z", "artworkUrl100": "https://x/100x100bb.jpg", "collectionViewUrl": "https://a/1"},
        {"wrapperType": "track", "artistName": "Lofsky", "trackName": "90 Days (feat. 10k Moss & Wxvy Jackson)",
         "collectionName": "90 Days (feat. 10k Moss & Wxvy Jackson) - Single", "collectionId": 2, "releaseDate": "2026-12-01T12:00:00Z"},
        {"wrapperType": "track", "artistName": "10k Moss", "trackName": "OLD", "collectionName": "OLD - Single",
         "collectionId": 3, "releaseDate": "2022-01-01T12:00:00Z"},
        {"wrapperType": "track", "artistName": "10k Moss", "trackName": "A", "collectionName": "TAPE", "collectionId": 4, "releaseDate": "2026-12-10T12:00:00Z"},
        {"wrapperType": "track", "artistName": "10k Moss", "trackName": "B (feat. KILLEMKEY)", "collectionName": "TAPE", "collectionId": 4, "releaseDate": "2026-12-10T12:00:00Z"},
    ]
    got = {i["id"]: i for i in parse_itunes("10k moss", res, today)}
    assert set(got) == {"itunes:1", "itunes:2", "itunes:4"}, got.keys()          # old release dropped, album grouped once
    assert got["itunes:1"]["kind"] == "release" and got["itunes:1"]["title"] == "New single: WEEZY"
    assert got["itunes:1"]["image"] == "https://x/600x600bb.jpg"
    assert got["itunes:2"]["kind"] == "collab" and got["itunes:2"]["with"] == ["Lofsky", "Wxvy Jackson"], got["itunes:2"]
    assert got["itunes:2"]["title"] == "Featured on 90 Days by Lofsky"
    assert got["itunes:4"]["title"] == "New album: TAPE (with KILLEMKEY)" and got["itunes:4"]["project"] == "TAPE"
    assert got["itunes:4"]["details"]["tracks"] == [{"name": "A", "with": []}, {"name": "B", "with": ["KILLEMKEY"]}]

    rss = """<rss><channel>
      <item><title>Toronto Rapper Casper TNG Signs Deal - Billboard</title><link>https://n/1</link><guid>g1</guid><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item>
      <item><title>Toronto Rapper Casper TNG Signs Deal - Other Outlet</title><link>https://n/2</link><guid>g2</guid><pubDate>Mon, 14 Dec 2026 11:00:00 GMT</pubDate></item>
      <item><title>Unrelated Toronto story - CBC</title><link>https://n/3</link><guid>g3</guid><pubDate>Mon, 14 Dec 2026 11:00:00 GMT</pubDate></item>
      <item><title>CasperTNG old story - CBC</title><link>https://n/4</link><guid>g4</guid><pubDate>Mon, 14 Dec 2020 11:00:00 GMT</pubDate></item>
    </channel></rss>"""
    news = parse_news("CasperTNG", rss, today)
    assert [n["id"] for n in news] == ["news:g1"], news                          # same story once, unrelated and old dropped
    assert news[0]["links"] == [{"label": "Billboard", "url": "https://n/1"}]
    assert parse_news("CasperTNG", rss, today, [norm("Toronto Rapper Casper TNG Signs Deal")]) == []

    atom = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
      <entry><yt:videoId>abc</yt:videoId><title>Tell Her Nun (feat. Someone)</title><published>2026-12-02T00:00:00+00:00</published></entry>
      <entry><yt:videoId>old</yt:videoId><title>Old</title><published>2021-12-02T00:00:00+00:00</published></entry></feed>"""
    vids = parse_youtube("100Bandplan", atom, today)
    assert [v["id"] for v in vids] == ["yt:abc"] and vids[0]["with"] == ["Someone"] and vids[0]["kind"] == "visual"
    print("check passed")


if __name__ == "__main__":
    check() if "--check" in sys.argv else main()
