"""The Dec 2026 redesign (after Common Supply, to the client's brief): the
header pills and the menu, the homepage's new sections (the moving photos,
Order ahead, Layers Run Club, Visit Layers from the locations), the partner
albums on /community, the Run Club page, the privacy policy and the footer
card. Seed assertions read the frozen seed (tests/fixtures/seed)."""
import json
import re

import content as C
import render
from conftest import ROOT, TODAY, edit, seed_root


def site(root=None):
    return render.Site(root=root or seed_root(), today=TODAY)


def built(s, *slots):
    s.manifest = {**s.manifest, **{x: {"widths": [480, 960], "aspect": 0.8} for x in slots}}
    return s


def test_header_pills_and_the_menu(repo):
    home = site().render("home")
    header = home[home.index('<header id="site-header"'):home.index("</header>")]
    assert ('<a id="header-order" class="pill pill--solid" href="https://layerssuperfoodbar.square.site" '
            'target="_blank" rel="noopener">Order ahead') in header
    # Shop: a disabled pill, not a link, until Business details has a Shop link
    assert '<button class="pill pill--off" type="button" aria-disabled="true">Shop <span class="pill__soon">(coming soon)</span></button>' in header
    assert header.count("<a ") == 2                         # the wordmark and Order ahead, nothing else
    menu = home[home.index('<nav class="drawer__nav"'):home.index("</nav>", home.index('<nav class="drawer__nav"'))]
    hrefs = re.findall(r'data-drawer href="([^"]+)"', menu)
    # five places, each followed by the other pages of its section, small under it
    assert hrefs == ["/menu", "/story", "/how-we-make-it", "/community", "/run-club", "/catering", "/visit", "/visit#faq"]
    assert "Our story" in menu and "Our Story" not in menu           # sentence case, the brand's rule
    assert '<a class="drawer__home" href="/">' in home
    assert "Gift cards" not in menu and "Loyalty" not in menu          # not set: not shown
    def links(d):
        d["ordering"].update(shop_url="https://layerssuperfoodbar.square.site/shop",
                             gift_cards_url="https://app.squareup.com/gift/layers",
                             loyalty_url="https://squareup.com/loyalty/layers")
    edit(repo, "site.json", links)
    home = site(repo).render("home")
    assert '<a class="pill" href="https://layerssuperfoodbar.square.site/shop" target="_blank" rel="noopener">Shop' in home
    assert "pill--off" not in home
    assert 'href="https://app.squareup.com/gift/layers" target="_blank" rel="noopener"><span class="drawer__arrow" aria-hidden="true">↳</span>Gift cards' in home
    assert '>Loyalty<span class="sr-only">' in home


def test_the_opening_and_its_moving_photos():
    slides = C.home_slides(C.load_all(seed_root())["pages"]["home"])
    s = built(site(), *[x[k] for x in slides for k in ("slot", "wide")])
    home = s.render("home")
    opening = home[home.index('<section id="who" class="opening"'):home.index("</section>", home.index('id="who"'))]
    assert '<h1 id="opening-title" class="opening__word"><img src="/assets/img/wordmark-cream.png" alt="Layers Superfood Bar"' in opening
    assert '<p class="opening__title">Real food. Functional fuel.</p>' in opening
    # one photo shows (and loads first); the others wait, each with its tall cut for phones
    assert opening.count('class="opening__photo is-on"') == 1 and opening.count('class="opening__photo"') == len(slides) - 1
    assert opening.count('fetchpriority="high"') == 1 and opening.count('loading="lazy"') == len(slides) - 1
    assert all(f"/assets/img/{x['slot']}-" in opening and f"/assets/img/{x['wide']}-" in opening for x in slides)
    assert 'data-opening-toggle aria-pressed="false" hidden>Pause</button>' in opening
    js = (ROOT / "public" / "assets" / "js" / "main.js").read_text()
    assert "photos.length < 2 || reduceMotion" in js                       # reduced motion: the first photo stays
    # a photo that isn't built in both cuts is left out rather than breaking the page
    bare = built(site(), *[x[k] for x in slides for k in ("slot", "wide")])
    bare.manifest = {k: v for k, v in bare.manifest.items() if not k.startswith("home/wide-")}
    assert "opening__photo" not in bare.render("home")


def test_order_ahead_links_to_the_square_categories_and_says_coming_soon(repo):
    home = site().render("home")
    card = home[home.index('class="order-card"'):home.index("</section>", home.index("order-card"))]
    assert '<h2 id="order-title" class="card-title">Order ahead, skip the line.</h2>' in card
    data = json.loads((seed_root() / "data" / "menu-fallback.json").read_text())
    ids = {c["name"]: c["items"][0]["category_id"] for c in data["categories"]}
    for name, cat in (("Layers Bowls", "Bowls"), ("Layers Smoothies", "Smoothies"),
                      ("Layers Wellness Market", "Wellness Market")):
        assert (f'<a class="arrow-row" href="https://layerssuperfoodbar.square.site/#{ids[cat]}" target="_blank" '
                f'rel="noopener"><span class="arrow-row__arrow" aria-hidden="true">↳</span>'
                f'<span class="arrow-row__name">{name}</span>') in card
    for name in ("Layers Breakfast Plates", "Layers Coffee"):
        assert (f'<span class="arrow-row arrow-row--soon"><span class="arrow-row__arrow" aria-hidden="true">↳</span>'
                f'<span class="arrow-row__name">{name}</span><span class="tag">Coming soon</span></span>') in card
    assert card.count("<a ") == 3                                    # coming soon: not links
    edit(repo, "pages/home.json", lambda d: d["order"]["categories"].insert(0, {"name": "Layers Tea", "coming_soon": True}))
    assert site(repo).render("home").index("Layers Tea") < site(repo).render("home").index("Layers Bowls")


RUN_CLUB = ["When", "Every Wednesday at 4:30 PM", "Where", "Layers Superfood Bar, Berkeley", "Routes",
            "3 mile, 5 mile &amp; Walk Crew", "Cost", "Free to join. No sign up required. Just show up."]


def test_run_club_on_the_homepage_and_its_own_page(repo):
    out = site().render_all()
    for key, h in (("home", "h2"), ("run-club", "h1")):
        html = out[key]
        assert '<p class="eyebrow">Layers Run Club</p>' in html
        assert re.search(f'<{h} id="[a-z-]+" class="runclub__title">The Wednesday Run</{h}>', html), key
        assert "Come as you are, move at your own pace, and meet the community." in html
        rows = re.findall(r'<div class="details__row"><dt>([^<]*)</dt><dd>([^<]*)</dd></div>', html)
        assert [x for row in rows for x in row] == RUN_CLUB, key
        assert '<p class="runclub__closing">Rain or shine, we move together.</p>' in html
    assert '<a class="pill pill--solid pill--lg" href="/run-club">See all Run Club photos</a>' in out["home"]
    assert 'data-edit="' + render.editor_link("pages/run-club") + '"' in out["home"]
    # the latest run's album: its first photos on the homepage, every photo on /run-club
    albums = json.loads((repo / "data" / "albums.json").read_text())
    photos = [{"src": f"/assets/albums/latest/{n:02d}-1600", "small": f"/assets/albums/latest/{n:02d}-960",
               "w": 1200, "h": 1600, "alt": f"Runners {n}"} for n in range(1, 7)]
    albums.insert(0, {"slug": "latest", "title": "The Wednesday Run", "page": "run-club", "count": 6,
                      "cover": "/assets/albums/latest/cover", "cover_widths": [480, 720, 960], "photos": photos})
    (repo / "data" / "albums.json").write_text(json.dumps(albums))
    out = site(repo).render_all()
    strip = out["home"][out["home"].index('<ul class="runclub__photos'):]
    strip = strip[:strip.index("</ul>")]
    assert strip.count("<li>") == 4 and 'alt="Runners 1"' in strip and "Runners 5" not in strip
    edit(repo, "pages/run-club.json", lambda d: d.update(home_photos=2))
    assert 'runclub__photos--2' in site(repo).render("home")
    page = out["run-club"]
    assert page.count('class="album-grid__photo"') == 6 and 'data-album-index="5"' in page
    assert '<script type="application/json" id="albums-data">' in page and 'id="album-viewer"' in page
    assert "Layers ×" not in page                                     # only the Run Club's own albums


def test_community_page_one_album_per_partner():
    html = site().render("community")
    titles = re.findall(r'<h2 class="album-grid__title" id="album-[a-z-]+-h">(.*?)</h2>', html)
    assert "Layers × <span>She Runs Berkeley</span>" in titles        # the partner's name stays on one line
    titles = [re.sub("<[^>]+>", "", t) for t in titles]
    assert titles == ["Layers × She Runs Berkeley", "Layers × INSYNC Running", "Layers × Project.eee",
                      "Layers × Cal Tri Delta", "Layers × Cal Alpha Phi", "Layers × Pique"]
    assert "Equinox" not in html                                      # no photos yet: an unpublished draft
    # a grid of every photo; each opens the viewer at itself, keyboard-reachable buttons
    assert html.count('class="album-grid__photo" type="button" data-album="insync-running"') == 11
    assert 'data-album="cal-tri-delta" data-album-index="3" aria-label="Open photo 4 of 4: ' in html
    assert 'data-edit="' + render.editor_link("albums/she-runs-berkeley") + '"' in html
    data = json.loads(html.split('<script type="application/json" id="albums-data">')[1].split("</script>")[0])
    day_albums = [a["slug"] for a in site()._albums("day")]
    assert day_albums
    assert [a["slug"] for a in data] == ["she-runs-berkeley", "insync-running", "project-eee", "cal-tri-delta",
                                         "cal-alpha-phi", "pique"] + day_albums
    css = (ROOT / "public" / "assets" / "css" / "styles.css").read_text()
    assert ".album-grid__photos{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr))" in css
    assert "@media (min-width:768px){.album-grid__photos{grid-template-columns:repeat(4,minmax(0,1fr))" in css
    # A Day at Layers, under the partners on the same page: cover tiles, none of the partners'
    page = site().render("community")
    assert page.count('id="album-viewer"') == 1 == page.count('id="albums-data"')
    day = page[page.index('id="day-in-the-life"'):]
    assert "Layers ×" not in day and "Behind the counter" in day and "Around Berkeley" in day
    js = (ROOT / "public" / "assets" / "js" / "main.js").read_text()
    assert "data-album-index" in js and "trapFocus(viewer, e)" in js and "touchend" in js


def test_community_photos_on_the_homepage_open_their_album(repo):
    """The live links lead to albums that exist; a photo without a link is just a photo."""
    live = C.load_all(ROOT)["pages"]["home"]["community"]
    slugs = {p.stem for p in (ROOT / "content" / "albums").glob("*.json")}
    links = [live["wide"]["link"]] + [q["link"] for q in live["squares"]]
    assert all(x == "/community" or x.removeprefix("/community#album-") in slugs for x in links), links
    assert '<a class="ed-media"' not in site().render("home")
    edit(repo, "pages/home.json", lambda d: d["community"]["wide"].update(link="/community#album-insync-running"))
    assert '<a class="ed-media" href="/community#album-insync-running"><picture' in site(repo).render("home")


def test_visit_layers_from_the_locations(repo):
    s = built(site(), "locations/layers-berkeley")
    home = s.render("home")
    card = home[home.index('<article class="loc"'):home.index("</article>")]
    assert '<h3 class="loc__name">Layers Berkeley</h3>' in card
    assert "2436 Channing Way, Berkeley, California 94704" in card
    hours = C.load_all(seed_root())["site"]["business"]["hours_url"].replace("&", "&amp;")
    assert f'href="{hours}" target="_blank" rel="noopener">See current hours' in card
    assert '<a class="pill pill--solid pill--lg" href="/visit">View store details</a>' in card
    assert ('href="https://www.google.com/maps/dir/?api=1&amp;destination=2436+Channing+Way,+Berkeley,+California+94704"'
            in card and ">Get directions<" in card)
    assert "/assets/img/locations/layers-berkeley-" in card
    # more locations can be added; an unpublished one isn't shown
    (repo / "content" / "locations" / "oakland.json").write_text(json.dumps(
        {"name": "Layers Oakland", "street": "1 Broadway", "city": "Oakland", "region": "California",
         "postal_code": "94607", "order": 2, "hours_url": "https://maps.app.goo.gl/oak"}))
    (repo / "content" / "locations" / "draft.json").write_text(json.dumps(
        {"name": "Layers Draft", "street": "1 A St", "city": "X", "region": "CA", "postal_code": "1", "published": False}))
    home = site(repo).render("home")
    assert home.count('<article class="loc"') == 2 and home.index("Layers Berkeley") < home.index("Layers Oakland")
    assert 'href="https://maps.app.goo.gl/oak"' in home and "Layers Draft" not in home


def test_footer_card_contact_follow_privacy(repo):
    home = site().render("home")
    foot = home[home.index('<footer id="visit-footer" class="foot">'):home.index("</footer>")]
    assert '<a href="mailto:layersjuicebar@gmail.com"><span aria-hidden="true">↳ </span>layersjuicebar@gmail.com</a>' in foot
    assert '>Instagram<span class="sr-only">' in foot and "TikTok" not in foot          # no TikTok link in the seed content: hidden
    assert '<a href="/privacy"><span aria-hidden="true">↳ </span>Privacy policy</a>' in foot
    assert 'src="/assets/img/wordmark-cream.png"' in foot
    edit(repo, "site.json", lambda d: d["social"].update(tiktok_url="https://www.tiktok.com/@layers"))
    assert 'href="https://www.tiktok.com/@layers" target="_blank" rel="noopener"><span aria-hidden="true">↳ </span>TikTok' in site(repo).render("home")


def test_privacy_policy_is_a_draft_for_review_and_says_what_the_site_does():
    out = site().render_all()
    html = out["privacy"]
    assert "<h1 class=\"story-head__title\">Privacy Policy</h1>" in html
    for fact in ("catering form", "Resend", "Turnstile", "Cloudflare", "GitHub Pages", "Cloudflare Web Analytics",
                 "doesn’t use cookies", "Google Fonts", "Square", "layersjuicebar@gmail.com"):
        assert fact in html, fact
    assert "https://layerssuperfoodbar.com/privacy" in out["home"] or 'href="/privacy"' in out["home"]
    assert "draft, have it reviewed" in C.PAGES["privacy"]          # the CMS screen says so


def test_removed_from_the_homepage_but_kept(repo):
    """The film, the specials band and Instagram are off the default
    homepage, still selectable; nothing on the live homepage lists hours."""
    live = C.load_all(ROOT)
    assert live["specials"] and not any(s["published"] for s in live["specials"] if s["slug"] == "phi-velvet")
    assert live["instagram"]["enabled"] is False
    assert C.home_layout(live["pages"]["home"]) == list(C.HOME_DEFAULT)
    for name in ("film", "specials", "instagram"):
        assert name in C.HOME_SECTIONS and name not in C.HOME_DEFAULT
    edit(repo, "pages/home.json", lambda d: d.update(layout={"sections": ["film"]}))
    assert 'class="ed ed--film"' in site(repo).render("home")


def test_every_page_is_one_or_two_taps_from_the_menu():
    """The menu lists every page, the other pages of a section under its first
    one; the same pages are tabs at the top of each other."""
    out = site().render_all()
    menu = {h for _, h, _ in render.DRAWER_LINKS}
    drawer = out["home"][out["home"].index('class="drawer__nav"'):]
    drawer = re.findall(r'href="(/[^"]*)"', drawer[:drawer.index("</nav>")])
    assert sorted(drawer) == sorted(menu | {h for tabs in render.SECTION_TABS for _, h, _ in tabs} | {"/visit#faq"})
    for tabs in render.SECTION_TABS:
        assert tabs[0][1] in menu
        for key, href, _ in tabs:
            html = out[key]
            nav = html[html.index('<nav class="tabs"'):]
            nav = nav[:nav.index("</nav>")]
            assert re.findall(r'href="([^"]+)"', nav) == [h for _, h, _ in tabs]
            assert f'href="{href}" aria-current="page"' in nav
            menu.add(href)
    for path in ("/how-we-make-it", "/run-club"):
        assert path in menu, path
    assert '<nav class="tabs"' not in out["home"] and '<nav class="tabs"' not in out["menu"]


def test_no_page_is_a_dead_end():
    """Every page leads on to at least one other page from its own content, and
    a link is never to the page it is on."""
    out = site().render_all()
    for key, cfg in render.PAGE_CONFIG.items():
        if cfg.get("noindex") or key in ("home", "privacy") or not out.get(key):
            continue
        main = out[key][out[key].index("<main"):out[key].index("</main>")]
        main = re.sub(r'<nav class="tabs".*?</nav>', "", main, flags=re.S)
        assert re.search(r'href="/[a-z]', main), key
    for key, links in render.NEXT_LINKS.items():
        if out.get(key):
            assert all(f'href="{href}"' in out[key] and href != f"/{render.PAGE_CONFIG[key]['out']}" for href, _ in links)


def test_pages_that_became_parts_of_another(tmp_path):
    """What we make, A Day at Layers and the FAQ are parts of other pages: shown
    there in full, and their old addresses forward to them."""
    s = site()
    out = s.render_all()
    written, urls = render.write_pages(s, out, tmp_path)
    redirects = (tmp_path / "_redirects").read_text()
    for key, old, new in (("what", "/what-you-get", "/how-we-make-it#what-we-make"),
                          ("day", "/day-in-the-life", "/community#day-in-the-life"), ("faq", "/faq", "/visit#faq")):
        host, anchor = new.split("#")
        page = out[next(k for k, c in s.pages.items() if f"/{c['out']}" == host)]
        assert f'id="{anchor}"' in page
        for it in s.page_content(key).get("items", []):
            assert render._esc(it.get("question") or it["heading"]) in page
        assert f'content="0; url=..{host}/#{anchor}"' in out[key] and f"{old} {new} 301" in redirects
        assert not any(u.endswith(old) for u in urls)
        assert not any(f'href="{old}"' in html for html in out.values() if html)
