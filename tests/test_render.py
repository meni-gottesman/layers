"""Page rendering (tools/render.py + templates/): every page renders, content
is escaped, and a CMS save (which drops empty values) changes nothing. Seed
assertions read the frozen seed (tests/fixtures/seed), never the live content."""
import json
import re

import pytest

import content as C
import render
from conftest import ROOT, TODAY, edit, seed_root



def ld_graph(html):
    """The page's structured data: its one JSON-LD graph, as a list of nodes."""
    return json.loads(html.split('<script type="application/ld+json">')[1].split("</script>")[0])["@graph"]


def business_ld(html):
    return next(n for n in ld_graph(html) if n["@type"] == "Restaurant")

def site(root=None, **kw):
    return render.Site(root=root or seed_root(), today=TODAY, **kw)


def home_layout(repo, *names):
    """Show these homepage sections, in this order (Page layout): the
    Instagram grid, the specials band and the bowls tiles are off by default."""
    edit(repo, "pages/home.json", lambda d: d.update(layout={"sections": list(names)}))


def test_every_published_page_renders():
    out = site().render_all()
    published = [k for k, v in out.items() if v is not None]
    assert set(published) == {"home", "menu", "story", "how", "what", "day", "catering", "faq", "visit", "404",
                              "community", "run-club", "privacy", "links", "photo-prep", "brand", "edit"}
    for k in published:
        assert out[k].startswith("<!DOCTYPE html>") and out[k].rstrip().endswith("</html>"), k


def test_drafts_render_too():
    """Unpublished pages still have to render, so publishing one can't break the build."""
    s = site()
    s.manifest = {**s.manifest, "gift/hero": {"widths": [480, 720], "aspect": 0.8},
                  "loyalty/side": {"widths": [480], "aspect": 1.0}}
    for key in ("gift-cards", "loyalty", "order"):
        assert "</html>" in s.render(key)




def test_content_is_escaped(repo):
    edit(repo, "pages/home.json", lambda d: d["hero"].update(line='<script>alert("x")</script>'))
    edit(repo, "faq.json", lambda d: d["items"][0].update(answer="[x](javascript:alert(1)) <b>hi</b>"))
    out = render.Site(root=repo, today=TODAY).render_all()
    assert "<script>alert" not in out["home"] and "&lt;script&gt;" in out["home"]
    assert "<details" in out["visit"] and "javascript:" not in out["visit"] and "<b>hi" not in out["visit"]


def test_business_details_flow_into_the_chrome(repo):
    def f(d):
        d["business"]["phone"] = "(510) 555-0123"
        d["social"]["tiktok_url"] = "https://www.tiktok.com/@layers"
        d["footer_tagline"] = "New tagline"
    edit(repo, "site.json", f)
    html = render.Site(root=repo, today=TODAY).render("visit")
    assert 'href="tel:5105550123"' in html and "New tagline" in html
    assert 'href="https://www.tiktok.com/@layers"' in html
    home = render.Site(root=repo, today=TODAY).render("home")
    ld = business_ld(home)
    assert ld["telephone"] == "(510) 555-0123" and "https://www.tiktok.com/@layers" in ld["sameAs"]


def test_no_opening_hours_only_the_google_maps_link(repo):
    """The site lists no opening hours (Dec 2026): no hours table, no "open
    now" label or its data, no openingHours for search engines — every page
    that mentions hours links to Google Maps instead."""
    edit(repo, "site.json", lambda d: d["business"].update(hours_url="https://maps.app.goo.gl/layers"))
    # an answer written when the site listed hours: "{hours}" becomes the link
    edit(repo, "faq.json", lambda d: d["items"][-1].update(answer="2436 Channing Way. {hours}."))
    out = render.Site(root=repo, today=TODAY).render_all()
    for key, html in out.items():
        if html is None:
            continue
        assert "layers-hours" not in html and "data-open-now" not in html and "data-hours" not in html, key
        assert "openingHours" not in html and "OpeningHoursSpecification" not in html, key
    for key in ("visit", "links"):
        assert 'href="https://maps.app.goo.gl/layers" target="_blank" rel="noopener">' in out[key], key
    home = out["home"]
    assert 'href="https://maps.app.goo.gl/layers" target="_blank" rel="noopener">See current hours' in home
    ld = business_ld(home)
    assert ld["hasMap"] == "https://maps.app.goo.gl/layers" and "openingHoursSpecification" not in ld


def test_square_links_in_text_say_so():
    faq = site().render("visit")
    assert ('<a href="https://layerssuperfoodbar.square.site" target="_blank" rel="noopener">online'
            '<span class="sr-only"> (opens Square in a new tab)</span></a>') in faq


def test_jsonld_cannot_close_its_script(repo):
    edit(repo, "site.json", lambda d: d["business"].update(name="Layers</script><script>alert(1)"))
    home = render.Site(root=repo, today=TODAY).render("home")
    assert "</script><script>alert(1)" not in home


def _scripts(html):
    """[(type, text)] of every <script> element, split the way a browser's
    tokenizer would at the FIRST "</script" (so a payload that ends early shows)."""
    out, rest = [], html
    while "<script" in rest:
        head, rest = rest.split("<script", 1)[1].split(">", 1)
        body, rest = rest.split("</script", 1)
        out.append((re.search(r'type="([^"]+)"', head).group(1) if 'type="' in head else "", body))
    return out


def test_hostile_text_cannot_change_how_the_page_parses(repo):
    """'<!--<script>' inside a <script> puts the HTML parser into its
    "double-escaped" state, where the next </script> no longer ends the
    script and the rest of the page is swallowed. The albums data and the
    schema.org JSON are written with <, > and & escaped, so they parse back
    to exactly the content."""
    evil = "Runners <!--<script> after the run & </script> <b>"
    # data/albums.json is what tools/build-albums.py writes from the album's alt texts
    p = repo / "data" / "albums.json"
    albums = json.loads(p.read_text())
    [a for a in albums if a.get("page", "day") == "day"][1]["photos"][0]["alt"] = evil      # A Day at Layers' 2nd
    p.write_text(json.dumps(albums))
    edit(repo, "site.json", lambda d: d["business"].update(name="Layers <!--<script>"))
    s = render.Site(root=repo, today=TODAY)
    day, home = s.render("community"), s.render("home")
    for html, kind in ((day, "application/json"), (home, "application/ld+json")):
        payloads = [body for t, body in _scripts(html) if t == kind]
        assert payloads and all("<" not in body and ">" not in body for body in payloads), kind
    data = json.loads(next(b for t, b in _scripts(day) if t == "application/json"))
    assert evil in [a["photos"][0]["alt"] for a in data]          # same text once parsed
    ld = business_ld(home)
    assert ld["name"] == "Layers <!--<script>"
    assert day.rstrip().endswith("</html>") and re.search(r'<script src="/assets/js/main\.js\?v=[0-9a-f]{10}" defer></script>', day)


def test_cms_save_leaves_every_page_unchanged(repo):
    """Pages CMS drops empty values ("", [], {}) when it saves (CMS_SPEC §8.2):
    rewrite every content file that way and the site must not change."""
    before = site().render_all()
    for p in (repo / "content").rglob("*.json"):
        p.write_text(C.dump_cms_json(json.loads(p.read_text())))
    after = render.Site(root=repo, today=TODAY).render_all()
    assert after == before


# ---------------------------------------------------------------------------
# The content features (CMS_SPEC §2.2–2.7, §9)
# ---------------------------------------------------------------------------
def _section(html, cls):
    """The <section …class="… cls …"> element's markup (up to its </section>)."""
    start = html.index(f'class="ed {cls}"') if f'class="ed {cls}"' in html else html.index(cls)
    return html[html.rindex("<section", 0, start):html.index("</section>", start)]


def test_instagram_grid_before_the_visit_band(repo):
    assert "ed--instagram" not in site().render("home")                 # off by default (Dec 2026)
    home_layout(repo, "community", "instagram", "visit")
    home = render.Site(root=repo, today=TODAY).render("home")
    ig = _section(home, "ed--instagram")
    assert home.index("ed--instagram") < home.index("visit-locs") and home.index("ed--community") < home.index("ed--instagram")
    assert '<ul class="ig__grid" role="list"' in ig and ig.count('class="ig__item"') == 4
    assert 'href="https://www.instagram.com/p/DeFwOJmj8zc/" target="_blank" rel="noopener"' in ig
    assert "Follow along" in ig and 'href="https://www.instagram.com/layerssuperfoodbar/"' in ig
    assert "/assets/img/instagram/1-480.webp" in ig and "smiling tricolor dog" in ig   # alt from the content
    assert "(opens Instagram in a new tab)" in ig
    assert "behold" not in home.lower() and "cdn" not in ig      # nothing fetched by visitors


def test_instagram_without_posts_shows_only_the_follow_link(repo):
    (repo / "data" / "instagram.json").unlink()
    home_layout(repo, "instagram")
    edit(repo, "instagram.json", lambda d: d.update(curated=[]))
    ig = _section(render.Site(root=repo, today=TODAY).render("home"), "ed--instagram")
    assert "Follow @layerssuperfoodbar" in ig and "ig__grid" not in ig


def test_instagram_switched_off_or_without_handle_and_posts(repo):
    (repo / "data" / "instagram.json").unlink()
    home_layout(repo, "instagram")
    edit(repo, "instagram.json", lambda d: d.update(enabled=False))
    assert "ed--instagram" not in render.Site(root=repo, today=TODAY).render("home")
    edit(repo, "instagram.json", lambda d: d.update(enabled=True, curated=[]))
    edit(repo, "site.json", lambda d: d["social"].update(instagram_handle=""))
    assert "ed--instagram" not in render.Site(root=repo, today=TODAY).render("home")


def test_specials_band_and_menu_card(repo):
    assert "ed--specials" not in site().render("home")                  # off by default (Dec 2026)
    home_layout(repo, "products", "specials", "community")
    s = render.Site(root=repo, today=TODAY)
    home, menu = s.render("home"), s.render("menu")
    band = _section(home, "ed--specials")
    assert home.index("ed--products") < home.index("ed--specials") < home.index("ed--community")
    assert "Phi Velvet" in band and "Made with Cal Alpha Phi" in band and "Limited time" in band
    assert "In store for a limited time." in band and "btn" not in band       # order button "none" (not on Square)
    assert "/assets/img/specials/phi-velvet-480.webp" in band and "Greek yogurt" in band
    assert menu.index("menu-specials") < menu.index('data-chip-rail') and "Phi Velvet" in menu


def test_specials_follow_their_switches_and_dates(repo):
    home_layout(repo, "specials")
    edit(repo, "specials/phi-velvet.json", lambda d: d.update(show_on_home=False))
    s = render.Site(root=repo, today=TODAY)
    assert "ed--specials" not in s.render("home") and "Phi Velvet" in s.render("menu")
    edit(repo, "specials/phi-velvet.json", lambda d: d.update(show_on_home=True, ends="2026-10-26"))
    s = render.Site(root=repo, today=TODAY)
    assert "Phi Velvet" not in s.render("home") and "Phi Velvet" not in s.render("menu")


def test_events_coming_up(repo):
    ev = repo / "content" / "events"
    ev.mkdir(exist_ok=True)
    (ev / "late.json").write_text(json.dumps({"title": "Pop-up", "date": "2026-11-12", "location": "Sproul"}))
    (ev / "soon.json").write_text(json.dumps({"title": "Run club", "date": "2026-11-07", "start_time": "08:30",
                                              "end_time": "10:00", "partner": "She Runs Berkeley"}))
    (ev / "past.json").write_text(json.dumps({"title": "Old news", "date": "2026-10-01"}))
    (ev / "draft.json").write_text(json.dumps({"title": "Secret", "date": "2026-11-20", "published": False}))
    s = render.Site(root=repo, today=TODAY)
    home = s.render("home")
    assert "Coming up" in home and home.index("Coming up") < home.index("See every community album")
    assert home.index("Run club") < home.index("Pop-up")
    assert '<time datetime="2026-11-07T08:30">Sat, Nov 7 · 8:30am–10am</time>' in home
    assert "Old news" not in home and "Secret" not in home
    assert "Run club" in s.render("links")


def test_no_events_no_list():
    assert "Coming up" not in site().render("home")


def test_announcement_bar(repo):
    edit(repo, "announcement.json", lambda d: d.update(enabled=True, message="Closed Thursday for Thanksgiving",
                                                        link_label="Hours", link_url="/visit", tone="butter",
                                                        starts="2026-10-20", ends="2026-11-27"))
    s = render.Site(root=repo, today=TODAY)
    for key in ("home", "menu", "visit"):
        html = s.render(key)
        assert '<body class="' in html and ' has-ann"' in html, key
        assert 'class="ann ann--butter"' in html and 'href="/visit">Hours</a>' in html
        assert html.index('id="ann"') < html.index('id="site-header"')
    edit(repo, "announcement.json", lambda d: d.update(ends="2026-10-26"))     # ended yesterday
    assert 'id="ann"' not in render.Site(root=repo, today=TODAY).render("home")


def test_no_announcement_no_markup():
    home = site().render("home")
    assert 'id="ann"' not in home and "has-ann" not in home


def test_links_page():
    s = site()
    out = s.render_all()
    links = out["links"]
    assert '<meta name="robots" content="noindex">' in links and 'rel="canonical"' not in links
    assert 'class="btn btn--sage btn--block" href="https://layerssuperfoodbar.square.site" target="_blank"' in links
    assert 'href="/menu">See the menu</a>' in links
    assert 'id="m-drawer"' not in links and "foot__card" not in links        # light chrome
    assert "Phi Velvet" in links                                                # active specials
    for key, html in out.items():
        if html and key != "links":
            assert 'href="/links"' not in html, key                           # not in any navigation


def test_links_page_off_and_out_of_the_sitemap(repo, tmp_path):
    s = site()
    out = s.render_all()
    _, urls = render.write_pages(s, out, tmp_path / "out")
    assert not any(u.endswith("/links") for u in urls) and (tmp_path / "out" / "links" / "index.html").exists()
    edit(repo, "links.json", lambda d: d.update(enabled=False))
    assert render.Site(root=repo, today=TODAY).render_all()["links"] is None


def test_hidden_menu_items_are_named_for_the_live_menu(repo):
    import conftest
    edit(repo, "menu.json", lambda d: [it.update(hidden=True) for it in d["items"] if it["square_name"] == "Mango Coco"])
    conftest.load_tool(repo / "tools" / "sync-menu-from-store.py", "sync_hidden_render").sync(offline=True)
    menu = render.Site(root=repo, today=TODAY).render("menu")
    assert 'data-hidden-ids="VLK7BDLF3CHWWWUKENU3PK4C"' in menu and "Mango Coco" not in menu
    assert "data-hidden-ids" not in site().render("menu")                   # none hidden: unchanged markup


# ---------------------------------------------------------------------------
# Review fixes (Oct 27 2026)
# ---------------------------------------------------------------------------
def test_line_breaks_typed_in_a_multi_line_box_are_kept(repo):
    edit(repo, "pages/home.json", lambda d: d["community"].update(text="First line <b>\nSecond line"))
    home = render.Site(root=repo, today=TODAY).render("home")
    assert '<p class="ed-text">First line &lt;b&gt;<br>\nSecond line</p>' in home
    assert render.line_breaks("No break & more") == "No break &amp; more"      # as {{ text }} would be


def test_analytics_only_on_the_live_site(repo):
    """The same build is the GitHub Pages preview and runs on localhost: the
    beacon is loaded by a script that checks the hostname first."""
    edit(repo, "site.json", lambda d: d.setdefault("analytics", {}).update(cloudflare_web_analytics_token="ab" * 16))
    home = render.Site(root=repo, today=TODAY).render("home")
    loader = re.search(r"<script>\(function\(\)\{var h=(\[[^\]]*\]);if\(h\.indexOf\(location\.hostname\)<0\)return;"
                       r".*?</script>", home, re.S)
    assert loader and json.loads(loader.group(1)) == ["layerssuperfoodbar.com", "www.layerssuperfoodbar.com"]
    beacon = re.search(r"setAttribute\('data-cf-beacon',(\"[^)]*\")\)", loader.group(0)).group(1)
    assert json.loads(json.loads(beacon)) == {"token": "ab" * 16}          # a JS string holding the JSON
    assert '<script defer src="https://static.cloudflareinsights.com' not in home      # never loaded directly
    assert "cloudflareinsights" not in site().render("home")                            # no token: nothing


def test_staff_pages_never_show_the_announcement(repo):
    edit(repo, "announcement.json", lambda d: d.update(enabled=True, message="Closed Thursday"))
    out = render.Site(root=repo, today=TODAY).render_all()
    assert 'id="ann"' in out["home"] and 'id="ann"' in out["links"]
    for key in ("photo-prep", "brand"):
        assert 'id="ann"' not in out[key] and "has-ann" not in out[key], key


def test_pages_without_a_description_use_the_default(repo):
    out = site().render_all()
    default = C.load_all(seed_root())["site"]["seo"]["default_description"]
    assert f'<meta name="description" content="{default}">' in out["links"]
    assert f'<meta name="description" content="{default}">' not in out["home"]          # its own


def test_story_wide_photos_follow_fewer_chapters(repo):
    edit(repo, "pages/story.json", lambda d: d.update(chapters=d["chapters"][:1]))
    story = render.Site(root=repo, today=TODAY).render("story")
    assert story.count("/assets/img/story/philosophy-") > 0 and story.count("/assets/img/story/journey-") > 0
    assert story.index("story/philosophy") < story.index("story/journey") < story.index("story/make-1")
    full = site().render("story")
    assert full.index('id="ch-2"') < full.index("story/philosophy") < full.index('id="ch-3"')   # seed: unchanged
    assert full.index('id="ch-3"') < full.index("story/journey") < full.index('id="ch-4"')


def test_an_event_without_a_photo_keeps_the_column(repo):
    ev = repo / "content" / "events"
    ev.mkdir(exist_ok=True)
    (ev / "a.json").write_text(json.dumps({"title": "With photo", "date": "2026-11-07",
                                           "image": "src-img/albums/02-run-clubs/14.jpg", "image_alt": "Runners"}))
    (ev / "b.json").write_text(json.dumps({"title": "Without", "date": "2026-11-08"}))
    s = render.Site(root=repo, today=TODAY)
    s.manifest = {**s.manifest, "events/a": {"widths": [240, 480], "aspect": 1.0}}
    home = s.render("home")
    without = home[home.index(">Without<") - 400:home.index(">Without<")]
    assert '<span class="event__media event__media--none" aria-hidden="true"></span>' in without
    (ev / "a.json").unlink()                                       # no photos at all: no empty column
    assert "event__media" not in render.Site(root=repo, today=TODAY).render("home")


@pytest.mark.parametrize("n,cols,sizes", [(1, 3, "(max-width: 720px) 50vw, 33vw"), (2, 3, "(max-width: 720px) 50vw, 33vw"),
                                          (3, 3, "(max-width: 720px) 33vw, 33vw"),
                                          (4, 4, "(max-width: 720px) 50vw, 25vw")])
def test_instagram_tiles_never_blow_up(repo, n, cols, sizes):
    (repo / "data" / "instagram.json").unlink()
    home_layout(repo, "instagram")
    edit(repo, "instagram.json", lambda d: d.update(count=n))
    s = render.Site(root=repo, today=TODAY)
    s.manifest = {**s.manifest, **{f"instagram/{i}": {"widths": [480, 720, 960], "aspect": 1.0} for i in range(1, 5)}}
    ig = _section(s.render("home"), "ed--instagram")
    assert f"--ig-cols:{cols};" in ig and ig.count('class="ig__item"') == n
    assert f'sizes="{sizes}"' in ig


def test_turnstile_widget_only_with_a_site_key(repo):
    """The server refuses forms without a token once TURNSTILE_SECRET is set,
    so the page must show the widget whenever the site key is set — and load
    nothing from Cloudflare while it isn't."""
    page = render.Site(root=repo, today=TODAY).render("catering")
    assert "challenges.cloudflare.com" not in page and 'class="form__turnstile' not in page
    edit(repo, "site.json", lambda d: d.setdefault("spam_check", {}).update(turnstile_site_key="0x4AAAAAAABkMYinukE8nzY"))
    page = render.Site(root=repo, today=TODAY).render("catering")
    assert 'data-sitekey="0x4AAAAAAABkMYinukE8nzY"' in page
    assert 'src="https://challenges.cloudflare.com/turnstile/v0/api.js"' in page


def test_structured_data_describes_each_page():
    s = site()
    out = s.render_all()
    for key, html in out.items():
        if html is None:
            continue
        has = '<script type="application/ld+json">' in html
        assert has != bool(s.pages[key].get("noindex")), key
    faq = {n["@type"]: n for n in ld_graph(out["visit"])}["FAQPage"]
    assert faq["mainEntity"] and all(q["acceptedAnswer"]["text"] and "](" not in q["acceptedAnswer"]["text"]
                                     for q in faq["mainEntity"])
    menu = {n["@type"]: n for n in ld_graph(out["menu"])}["Menu"]
    assert all(i["offers"]["priceCurrency"] == "USD" for s in menu["hasMenuSection"] for i in s["hasMenuItem"])
    ev = {n["@type"]: n for n in ld_graph(out["run-club"])}["Event"]
    assert ev["eventSchedule"]["repeatFrequency"] == "P1W" and ev["location"] == {"@id": render.SITE_URL + "/#business"}
    crumbs = {n["@type"]: n for n in ld_graph(out["story"])}["BreadcrumbList"]["itemListElement"]
    assert [c["position"] for c in crumbs] == [1, 2]


def test_llms_txt_lists_the_public_pages_and_answers(tmp_path):
    s = site()
    rendered = s.render_all()
    render.write_pages(s, rendered, tmp_path)
    txt = (tmp_path / "llms.txt").read_text()
    assert txt.startswith("# ") and "## Pages" in txt and "## Frequently asked questions" in txt
    assert "/edit" not in txt and "/brand" not in txt          # staff tools stay out


def test_style_and_script_addresses_change_with_the_file(tmp_path):
    """A browser may keep the old file for minutes: a new version needs a new address."""
    f = tmp_path / "public" / "assets" / "css" / "x.css"
    f.parent.mkdir(parents=True)
    s = render.Site(root=ROOT, today=TODAY)
    s.root = tmp_path
    f.write_text("a{}")
    one = s.versioned("/assets/css/x.css")
    f.write_text("b{}")
    two = s.versioned("/assets/css/x.css")
    assert re.fullmatch(r"/assets/css/x\.css\?v=[0-9a-f]{10}", one) and one != two
    for key, html in render.Site(root=ROOT, today=TODAY).render_all().items():
        if html:
            assert not re.search(r'(?:href|src)="/assets/(?:css|js)/[^"?]+"', html), key
