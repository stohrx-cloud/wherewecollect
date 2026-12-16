# wherewecollect feed

A phone-first timeline of Toronto underground rap news for the @wherewecollect Instagram page.

- `crawl/crawl.py` runs every morning (GitHub Actions) and adds new releases, collabs, videos and news to `data/items.json`.
- The site (`index.html`, `app.js`, `style.css`) shows the timeline and lets the owner queue posts, add tips and edit the artist list.
- `FOR-CLAUDE.md` tells Claude how to do the daily research pass and how to build queued posts.
- `tools/` is the slide renderer. `STYLE.md` is the house style.

Check the crawl without the network: `python crawl/crawl.py --check`.
