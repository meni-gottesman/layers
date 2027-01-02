"""
Renders every page of the site from content/ through the Jinja2 templates in
templates/ and writes the result to public/.

  python3 tools/build.py          # the whole build (validate, menu, photos, albums, pages)
  python3 tools/build-pages.py    # pages only, from the photos/albums already built

Content (what the manager edits) comes from content/ via tools/content.py.
Technical page settings — output path, header mode, nav item, body class,
preloads, JSON-LD — live in PAGE_CONFIG below, never in editable content.

Templates get one context with ALL the loaded content (site, menu, faq,
pages, specials, events, albums, locations, announcement, instagram, links),
the date-filtered feature views (announcement_active, specials_active,
events_upcoming, instagram_posts — "today" is the shop's date, or --today)
plus a few helpers:

  pic(slot, sizes=…, eager=False, mobile=None, …)  responsive <picture>; the alt
        text comes from the content field the slot is bound to in
        src-img/slot-specs.json (e.g. home/fresh-1 -> pages/home photos.fresh_1)
  md(text) / md_inline(text)    the safe text format (tools/textfmt.py)
  menu_html()                   the menu block
  albums_html(page), album_grids_html(page), album_photos(page, n)   the photo
        albums: cover tiles (A Day at Layers), a grid per album (Community,
        Run Club) and the latest run's first photos (the homepage)
  locations, hours_url          "Visit Layers" (content/locations) and the
        "See current hours" link (Google Maps; the site lists no hours)
  link_target(url), link_hint(url)   new-tab attributes + screen-reader hint
        for links to other sites (none for pages on this site)
  event_when(event), special_rows   dates and times as the site writes them
  delivery_links                [(name, url)] DoorDash / Uber Eats, only those set
  edit_url(key), edit_attr(url, label), editor_url, edit_page   the Edit
        buttons (staff mode, main.js): a content key's screen in Pages CMS
        (EDITOR_URL, editor_link), the data-edit attributes that mark a
        region, and this page's own screen
  more_sections, link_ok        a page's "More sections" (sections_view) for
        partials/sections.html, and the link check its buttons use
  link_live(url)                False for a link to one of the site's pages
        that is switched off: such a link isn't drawn (buttons, the
        announcement's link, /links, events, links in formatted text)
  notes                         /edit's "Worth a look": this build's warnings
  versioned(url)     a style/script address that changes with the file
  brand_colours(), png_size(url), qr_codes   the /brand staff page: colour
        tokens read from styles.css, logo sizes, the print QR codes (tools/qr.py)

The site's pages are PAGE_CONFIG plus the pages the manager makes herself
(content/custom-pages/<address>.json → "custom/<address>", Site.pages),
linked from the menus as their "Show it in" asks (nav_links; the main menu
takes only names that fit, content.custom_page_links, and header_more says
when the phone menu takes over).

JSON inside <script> (the albums data, schema.org) is written with <, > and &
escaped (script_json), so no text a manager types can end the script early or
switch the HTML parser into another state ("</script>", "<!--<script>").

Chrome edits happen in templates/base.html and templates/partials/ — never in
public/*.html, which are build output.
"""
import hashlib
import json
import pathlib
import re
import sys
import urllib.parse

import jinja2
from markupsafe import Markup, escape

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import content as content_mod  # noqa: E402
import hours  # noqa: E402
import instagram  # noqa: E402
import qr  # noqa: E402
import textfmt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE_URL = "https://layerssuperfoodbar.com"
# Where visits are counted (Cloudflare Web Analytics): the live site only.
# The same build is also published as the GitHub Pages preview and opened
# locally; the beacon's loader in templates/base.html checks the hostname, so
# those visits never reach the numbers.
PRODUCTION_HOSTS = (urllib.parse.urlsplit(SITE_URL).hostname, "www." + urllib.parse.urlsplit(SITE_URL).hostname)
GEO = {"@type": "GeoCoordinates", "latitude": 37.86674, "longitude": -122.25940}

# The header (Dec 2026 redesign, after Common Supply): the menu button on the
# left, the wordmark, and two pills on the right — "Order ahead" (the Square
# store) and "Shop" (site.json → Shop link; a disabled "Shop (coming soon)"
# pill while it's empty). No text links in the header itself: the menu button
# opens a short menu (DRAWER_LINKS, then her pages set to "Main menu and
# footer"), with Gift cards / Loyalty (when their Square links are set)
# smaller at its foot. The pages that belong to one of these sit under it in the
# menu and are tabs at the top of it (SECTION_TABS); the wordmark goes home. HEADER_LINKS stays for the width rules of her pages
# (content.custom_page_links) and is empty.
HEADER_LINKS = []

# Pages that read as one section: the same tabs at the top of each, the first
# one being the section's link in the menu, the others listed under it there.
SECTION_TABS = [
    [("story", "/story", "Our story"),
     ("how", "/how-we-make-it", "How we make it")],
    [("community", "/community", "Layers in the Community"),
     ("run-club", "/run-club", "Layers Run Club")],
]

# The menu, in this order. Every page is in it: the other pages of a section
# sit under its first one, and so does the FAQ, a part of Visit.
DRAWER_LINKS = [
    ("menu", "/menu", "Menu"),
    ("story", "/story", "Our story"),
    ("community", "/community", "Layers in the Community"),
    ("catering", "/catering", "Catering"),
    ("visit", "/visit", "Visit"),
]
DRAWER_SUB = {**{tabs[0][0]: tabs[1:] for tabs in SECTION_TABS}, "visit": [("faq", "/visit#faq", "FAQ")]}

# Where a page leads when it has no closing words and buttons of its own, so
# none is a dead end: two quiet buttons at its foot (base.html). A page is
# called the same thing here, in the menu and in the tabs.
NEXT_LINKS = {
    "menu": [("/how-we-make-it", "How we make it"), ("/visit", "Visit")],
    "community": [("/run-club", "Layers Run Club"), ("/catering", "Catering")],
    "run-club": [("/community", "Layers in the Community"), ("/visit", "Visit")],
    "catering": [("/menu", "Explore the menu"), ("/visit#faq", "FAQ")],
    "visit": [("/menu", "Explore the menu"), ("/run-club", "Layers Run Club")],
}


def section_tabs(nav):
    """The tabs of the section a page belongs to; empty for a page on its own."""
    return next((tabs for tabs in SECTION_TABS if nav in [k for k, _, _ in tabs]), [])


# The footer card: Contact and Follow us come from Business details; these
# links follow them (then her pages set to show in the footer).
FOOTER_LINKS = [("privacy", "/privacy", "Privacy policy")]

HERO_MEDIA_WIDE = "(min-width: 721px) and (orientation: landscape), (min-width: 1101px)"
HERO_MEDIA_NARROW = "(max-width: 720px), (orientation: portrait) and (max-width: 1100px)"

# Technical settings per page. "content" is the content file the page renders
# ("pages/<key>", "menu" or "faq"); "out" the output slug (index/404 sit at the
# root, every other page is <out>/index.html so clean URLs work on any host).
#   header   "hero" = transparent over a full-bleed hero, solid on scroll (Home);
#            "static" = solid from the top (every other page)
#   signoff  True adds the brand sign-off band above the footer (off: the footer closes every page)
#   part_of  (page key, anchor): this content is a part of that page (its
#            template draws it from parts.<key>); its own old address only
#            forwards there (templates/pages/moved.html, and _redirects)
#   preload  [(slot, target width, sizes, media)] hero images to preload
PAGE_CONFIG = {
    "home": {"content": "pages/home", "out": "index", "template": "home", "nav": "home",
             "body": "page-home", "signoff": False},
    "menu": {"content": "menu", "out": "menu", "template": "menu", "nav": "menu", "body": "page-menu"},
    "story": {"content": "pages/story", "out": "story", "template": "story", "nav": "story", "body": "page-story"},
    "how": {"content": "pages/how", "out": "how-we-make-it", "template": "how", "nav": "how",
            "body": "page-story page-how"},
    "what": {"content": "pages/what", "out": "what-you-get", "template": "moved", "nav": "how", "body": "page-moved",
             "part_of": ("how", "what-we-make"), "noindex": True, "analytics": False},
    "day": {"content": "pages/day", "out": "day-in-the-life", "template": "moved", "nav": "community", "body": "page-moved",
            "part_of": ("community", "day-in-the-life"), "noindex": True, "analytics": False},
    "catering": {"content": "pages/catering", "out": "catering", "template": "catering", "nav": "catering",
                 "body": "page-catering"},
    "faq": {"content": "faq", "out": "faq", "template": "moved", "nav": "visit", "body": "page-moved",
            "part_of": ("visit", "faq"), "noindex": True, "analytics": False},
    "visit": {"content": "pages/visit", "out": "visit", "template": "visit", "nav": "visit", "body": "page-visit"},
    "community": {"content": "pages/community", "out": "community", "template": "community", "nav": "community",
                  "body": "page-community"},
    "run-club": {"content": "pages/run-club", "out": "run-club", "template": "run-club", "nav": "run-club",
                 "body": "page-run-club"},
    "privacy": {"content": "pages/privacy", "out": "privacy", "template": "privacy", "nav": "privacy",
                "body": "page-privacy"},
    "404": {"content": "pages/404", "out": "404", "template": "404", "nav": "", "body": "page-404", "noindex": True},
    # Unpublished until their "published" switch is turned on in the CMS. They
    # are not in the navigation; adding a nav link is a developer change.
    "gift-cards": {"content": "pages/gift-cards", "out": "gift-cards", "template": "gift-cards", "nav": "gift",
                   "body": "page-gift"},
    "loyalty": {"content": "pages/loyalty", "out": "loyalty", "template": "loyalty", "nav": "loyalty",
                "body": "page-loyalty"},
    # The Instagram "link in bio" page (content/links.json): light chrome, never
    # indexed, not in the navigation or sitemap. Published while "enabled".
    "links": {"content": "links", "out": "links", "template": "links", "nav": "", "body": "page-links",
              "signoff": False, "noindex": True},
    # Staff tools (CMS_SPEC §11): plain developer copy, not editable content,
    # light chrome (templates/tool.html), never indexed, not in the navigation
    # or sitemap, and left out of the visitor analytics (staff visits would
    # skew them). /photo-prep makes a photo small enough for the CMS upload
    # limit in the browser; /brand is the brand kit (logos, colours, type, QR).
    "photo-prep": {"content": None, "out": "photo-prep", "template": "photo-prep", "nav": "photo-prep",
                   "body": "page-tool page-photo-prep", "signoff": False, "noindex": True, "analytics": False,
                   "tool": True,
                   "seo": {"title": "Prepare a photo | Layers staff tools", "description": ""}},
    "brand": {"content": None, "out": "brand", "template": "brand", "nav": "brand", "body": "page-tool page-brand",
              "signoff": False, "noindex": True, "analytics": False, "tool": True,
              "seo": {"title": "Brand kit | Layers staff tools", "description": ""}},
    # /edit: the start page for changing the website — turns the Edit buttons
    # on (staff mode, main.js) and links straight into the editor.
    "edit": {"content": None, "out": "edit", "template": "edit", "nav": "edit", "body": "page-tool page-edit",
             "signoff": False, "noindex": True, "analytics": False, "tool": True,
             "seo": {"title": "Edit the website | Layers staff tools", "description": ""}},
    # Developer draft: the embedded Square store (see templates/pages/order.html).
    "order": {"content": None, "out": "order", "template": "order", "nav": "order", "body": "page-order",
              "signoff": False, "published": False,
              "seo": {"title": "Order | Layers Superfood Bar",
                      "description": "Order Layers smoothies and bowls online for pickup at 2436 Channing Way, "
                                     "Berkeley. Ordering and payment run securely through Square."}},
}
CONFIG_DEFAULTS = {"header": "static", "signoff": False, "noindex": False, "preload": [],
                   "analytics": True, "tool": False}
# A page of the manager's own (content/custom-pages/<address>.json) is added
# to the site's pages as "custom/<address>" with these settings
# (Site.pages); its address is its output folder.
CUSTOM_CONFIG = {"template": "custom", "body": "page-custom"}

# The /brand page's colour swatches: (CSS token, name, where it's used). The hex
# values are read from the :root tokens in public/assets/css/styles.css at
# build time, so the brand kit can't drift from the site.
BRAND_COLOURS = [
    ("bop", "Layers green", "The brand colour: buttons, labels, the footer."),
    ("ground", "Wall", "The page background, sampled from the shop's limewash wall."),
    ("ink", "Ink", "Headings and text."),
    ("warm-white", "Cream", "Text and the logo on photos and on the green."),
    ("bop-deep", "Deep green", "Pressed and hover states of green buttons."),
    ("stone", "Stone", "Small print and secondary text."),
    ("butter", "Butter", "Light buttons on photos and on the green."),
    ("sand", "Sand", "Thin dividing lines."),
]

# Delivery services shown on Visit and /links when their link is set
# (content/site.json → Ordering): (key, name).
DELIVERY = [("doordash_url", "DoorDash"), ("ubereats_url", "Uber Eats")]

# ---------------------------------------------------------------------------
# The website editor (Pages CMS). The "Edit" buttons on the site (staff mode,
# public/assets/js/main.js), the floating editing bar and the /edit start
# page all link into it, with the app's own address scheme (the routes in
# app/(main)/[owner]/[repo]/[branch]/ of Pages CMS v2.1.8):
#   a single file    /file/<name>
#   a collection     /collection/<name>
#   one entry        /collection/<name>/edit/<path>
#   a new entry      /collection/<name>/new
#   a photo library  /media/<name>
# <name> is the entry's `name` in .pages.yml (a sidebar group doesn't change
# it); <path> is the entry's repo path ("content/specials/phi-velvet.json"),
# encoded the way the app encodes it (encodeURIComponent, so "/" is %2F) —
# except the dot before "json", written %2E. The app's proxy treats any
# address ending in ".<letters>" as a file (proxy.ts isStaticAsset) and then
# doesn't note where the visitor was going, so after signing in she would
# land on the Projects page instead of the special she pressed Edit on.
# With %2E the address has no extension, the app returns her to it after
# signing in, and the page still gets "phi-velvet.json" (checked with
# Next.js 16.2.1, the version the app uses, and its proxy: docs/dev/CMS.md).
# To point every button and the guide's link at another repository or
# branch, change REPO and BRANCH — nothing else. tests/test_edit_mode.py
# checks every link against .pages.yml. REPO is also the repository the
# "Is my change live?" status asks GitHub about (main.js reads it back from
# the editor's address, /edit's card carries it as data-repo).
# ---------------------------------------------------------------------------
REPO, BRANCH = "meni-gottesman/layers", "main"
EDITOR_URL = f"https://app.pagescms.org/{REPO}/{BRANCH}"
HANDBOOK_URL = f"https://github.com/{REPO}/blob/{BRANCH}/docs/HANDBOOK.md"     # the manager's guide, on /edit

# The .pages.yml entry for each single content file: {content key: name}.
CMS_FILES = {"site": "site", "announcement": "announcement", "instagram": "instagram",
             "links": "links", "menu": "menu", "faq": "faq",
             **{f"pages/{k}": ("not-found" if k == "404" else k) for k in content_mod.PAGES}}
# The .pages.yml collections: {content folder: name}.
CMS_COLLECTIONS = {"specials": "specials", "events": "events", "albums": "albums", "locations": "locations",
                   "custom-pages": "custom-pages"}
# The .pages.yml media libraries: {key: name}. "media:photos" opens the photo library.
CMS_MEDIA = {"photos": "photos"}


def uri_component(s):
    """JavaScript's encodeURIComponent, which Pages CMS uses for each part of its addresses."""
    return urllib.parse.quote(str(s), safe="-_.!~*'()")


def editor_link(target):
    """The editor's address for a content key:
         "pages/home", "site", "menu" …   the file             …/file/home
         "albums", "custom-pages" …        the collection list  …/collection/albums
         "specials/phi-velvet" …           one entry            …/collection/specials/edit/content%2Fspecials%2Fphi-velvet.json
         "new:custom-pages"                a new entry          …/collection/custom-pages/new
         "media:photos"                    a photo library      …/media/photos
    An unknown key is a KeyError: a typo in a template stops the build
    instead of shipping a button that opens the wrong screen."""
    if target.startswith("media:"):
        return f"{EDITOR_URL}/media/{uri_component(CMS_MEDIA[target[6:]])}"
    if target.startswith("new:"):
        return f"{EDITOR_URL}/collection/{uri_component(CMS_COLLECTIONS[target[4:]])}/new"
    if target in CMS_FILES:
        return f"{EDITOR_URL}/file/{uri_component(CMS_FILES[target])}"
    if target in CMS_COLLECTIONS:
        return f"{EDITOR_URL}/collection/{uri_component(CMS_COLLECTIONS[target])}"
    coll, _, slug = target.partition("/")
    if coll not in CMS_COLLECTIONS or not slug:
        raise KeyError(f"no editor screen for {target!r}")
    return (f"{EDITOR_URL}/collection/{uri_component(CMS_COLLECTIONS[coll])}/edit/"
            f"{uri_component(f'content/{coll}/{slug}')}%2Ejson")      # %2E: see above


# The screen widths below which the phone menu takes over, when her pages
# make the main menu longer (styles.css .header--more-<width>). The site's
# own menu hands over below 1101 px; above 1260 px the row has all the room
# it will ever have (the column stops growing at 1240 px).
HEADER_WIDTHS = (1140, 1180, 1220, 1260)
SCROLLBAR_PX = 17           # a classic scrollbar takes this from the width a media query sees


def header_more(names):
    """The header's classes for her pages' names in the main menu:
    "header--more" (links 20 px apart) and, when the row needs more room
    than the site's own 1100 px give it, "header--more-<width>" — the
    smallest of HEADER_WIDTHS at which it still fits with room to spare
    (content.NAV_EDGES_PX). content.custom_page_links only lets in names
    that fit at the widest, so one of them always does: the desktop menu
    never crowds and never disappears. "Run club" alone changes nothing."""
    if not names:
        return ""
    need = content_mod.nav_needed(names) + content_mod.NAV_EDGES_PX + SCROLLBAR_PX
    width = next((w for w in (1100, *HEADER_WIDTHS) if need <= w), HEADER_WIDTHS[-1])
    return "header--more" if width == 1100 else f"header--more header--more-{width}"


def edit_attr(url, label):
    """The attributes that mark a region of a page as editable. main.js shows
    an "✎ Edit" button there in staff mode (turned on with ?edit) and does
    nothing at all for visitors, so the page looks and loads the same.
    label: what the button edits, as a whole phrase ("Edit the opening
    hours"); the button shows "Edit" and the rest on hover and to screen
    readers."""
    if not url:
        return ""
    return Markup(f' data-edit="{_esc(url)}" data-edit-label="{_esc(label)}"')


class BuildError(Exception):
    """A problem the build can explain in plain English."""


def plain_text(md):
    """Markdown answer text as plain sentences: links keep their words, ** and _ go."""
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", md or "")
    s = re.sub(r"(\*\*|__|\*|_)(.+?)\1", r"\2", s)
    return re.sub(r"\s+", " ", s).strip()


def script_json(obj):
    """JSON to sit inside a <script> element. "<", ">" and "&" become \\u003c,
    \\u003e and \\u0026 (still the same JSON once parsed), so nothing in the
    content — "</script>", "<!--<script>" — can end the script or change how
    the browser parses the rest of the page."""
    return (json.dumps(obj, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def line_breaks(text):
    """The `br` filter, for copy typed in a multi-line box that isn't
    formatted text (content.Text multiline=True): each line escaped, the
    manager's line breaks kept as <br>. Text without line breaks comes out
    exactly as {{ text }} would."""
    lines = re.split(r"\r\n|\r|\n", str(text).strip("\r\n"))
    return Markup("<br>\n".join(str(escape(line)) for line in lines))


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _cat_id(name):
    return "cat-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


class Site:
    """Everything a page render needs: content, photo manifest, slot specs."""

    def __init__(self, content=None, root=ROOT, today=None):
        self.root = pathlib.Path(root)
        self.c = content if content is not None else content_mod.load_all(self.root)
        self.today = today or hours.shop_today()
        man = self.root / "src-img" / "media-manifest.json"
        self.manifest = json.loads(man.read_text()) if man.is_file() else {}
        self.specs = json.loads((self.root / "src-img" / "slot-specs.json").read_text())
        self.square = self.c["site"]["ordering"]["square_url"]
        self.hours_url = self.c["site"]["business"]["hours_url"].strip()
        self.env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(str(self.root / "templates")),
            autoescape=True, undefined=jinja2.StrictUndefined,
            trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True)
        self.env.filters["tel"] = lambda s: re.sub(r"[^\d+]", "", str(s))
        self.env.filters["br"] = line_breaks
        self.env.globals.update(pic=self.pic, md=self.md, md_inline=self.md_inline, faq_answer=self.faq_answer,
                                menu_html=self.menu_html, albums_html=self.albums_html,
                                album_grids_html=self.album_grids_html, album_photos=self.album_photos,
                                link_target=self.link_target,
                                link_hint=self.link_hint, event_when=self.event_when,
                                brand_colours=self.brand_colours, png_size=self.png_size, versioned=self.versioned,
                                edit_url=editor_link, edit_attr=edit_attr, editor_url=EDITOR_URL,
                                repo_slug=REPO, repo_branch=BRANCH, handbook_url=HANDBOOK_URL, link_live=self.link_live,
                                link_ok=lambda u: content_mod.url_ok(str(u)) and self.link_live(u))
        self._instagram = None
        self._live = None
        # "Worth a look" on /edit: the warnings of this build (tools/build.py
        # sets them after the content check), so the manager sees them on the
        # page she starts from — not only in the build report.
        self.notes = []
        # every page the site makes: PAGE_CONFIG plus the pages of her own
        self.custom = {p["slug"]: p for p in self.c.get("custom-pages", [])
                       if p["slug"] not in content_mod.RESERVED_ADDRESSES and content_mod.ADDRESS.fullmatch(p["slug"])}
        self.pages = {**PAGE_CONFIG, **{f"custom/{slug}": {**CUSTOM_CONFIG, "content": f"custom-pages/{slug}",
                                                          "out": slug, "nav": f"custom:{slug}",
                                                          # "Nowhere (just the link)": unlisted — kept out of
                                                          # Google and the sitemap, as the handbook promises
                                                          "noindex": self.custom[slug].get("show_in") == "none"}
                                        for slug in sorted(self.custom)}}

    # ------------------------------------------------------------------ text
    def hint_for(self, url):
        """Screen-reader hint for an external link: Square links say so, like
        every hand-written Order link on the site."""
        return " (opens Square in a new tab)" if url.startswith(self.square.rstrip("/")) else textfmt.DEFAULT_HINT

    def md(self, text, p_class=None):
        return textfmt.block(text, p_class=p_class, hint_for=self.hint_for, link_ok=self.link_live)

    def md_inline(self, text):
        return textfmt.inline(text, hint_for=self.hint_for, link_ok=self.link_live)

    def link_live(self, url):
        """False for a link to one of the site's pages that is switched off
        (a page of her own, Gift Cards, the link-in-bio page): the templates
        and the text format don't draw it, so a visitor never meets a button
        to "page not found". The validator reports it as worth a look, and the
        link comes back by itself when the page is switched on. A link to a
        page that doesn't exist at all is a validator error (a typo), so it
        never gets this far; links to other sites and to files are left alone."""
        path = content_mod.site_page(url)
        if path is None:
            return True
        if self._live is None:
            self._live = {self.path_of(k): bool(self.published(k)) for k in self.pages}
        return self._live.get(path, True)

    def link_target(self, url):
        """Links to other sites open in a new tab, like every external link on the site."""
        return Markup(' target="_blank" rel="noopener"') if str(url).startswith("https://") else ""

    def link_hint(self, url):
        url = str(url)
        if not url.startswith("https://"):
            return ""
        hint = (" (opens Instagram in a new tab)" if instagram._host(url) in instagram.IG_HOSTS
                else self.hint_for(url))
        return Markup(f'<span class="sr-only">{escape(hint)}</span>')

    def event_when(self, e):
        """("2026-11-08T09:00", "Sat, Nov 8 · 9am–11am") — the <time> value and the words."""
        d = hours.parse_date(e["date"])
        words = f"{d:%a}, {d:%b} {d.day}"
        stamp = e["date"]
        if hours.parse_time(e["start_time"]) is not None:
            stamp += f"T{e['start_time']}"
            words += f" · {hours.t12(e['start_time'])}"
            if hours.parse_time(e["end_time"]) is not None:
                words += f"–{hours.t12(e['end_time'])}"
        return stamp, words

    def faq_answer(self, text):
        """An answer paragraph. "{hours}" (from when the site listed opening
        hours) becomes a "See current hours" link to Google Maps."""
        html = str(self.md(text, p_class="body"))
        if "{hours}" in html:
            link = (f'<a href="{escape(self.hours_url)}" target="_blank" rel="noopener">See current hours'
                    f'<span class="sr-only"> (opens Google Maps in a new tab)</span></a>')
            html = html.replace("{hours}", link)
        return Markup(html)

    # ------------------------------------------------------------------ photos
    def photo_for(self, slot):
        """The content photo a slot is bound to ({image, alt, focus, zoom}), or None."""
        spec = self.specs.get(slot) or {}
        binding = spec.get("content")
        if not binding:
            return None
        src, field = binding.split(":", 1)
        doc = self.c["pages"][src.split("/", 1)[1]] if src.startswith("pages/") else self.c[src]
        val = content_mod.get_path(doc, field)
        return {"image": val, "alt": ""} if isinstance(val, str) else val

    def _srcset(self, slot, ext):
        base = f"/assets/img/{slot}"
        return ", ".join(f"{base}-{w}.{ext} {w}w" for w in self.manifest[slot]["widths"])

    def _need(self, slot):
        if slot not in self.manifest:
            raise BuildError(f"The photo for “{slot}” hasn’t been built yet. Run python3 tools/build.py "
                             "(it builds the photos before the pages).")
        return self.manifest[slot]

    def pic(self, slot, sizes="100vw", eager=False, mobile=None, mmedia="(max-width: 720px)", msizes="100vw",
            id=None, class_=None, style=None, alt=None):
        """<picture> with WebP + JPEG srcsets across every width the photo build made."""
        m = self._need(slot)
        widths, aspect = m["widths"], m["aspect"]
        fallback = min(widths, key=lambda w: abs(w - 1440))
        w, h = fallback, round(fallback / aspect)
        if alt is None:
            photo = self.photo_for(slot)
            alt = (photo or {}).get("alt", "")
        extra = ""
        if id:
            extra += f' id="{_esc(id)}"'
        if class_:
            extra += f' class="{_esc(class_)}"'
        if style:
            extra += f' style="{_esc(style)}"'
        load = ' fetchpriority="high"' if eager else ' loading="lazy"'
        out = ["<picture>"]
        if mobile:
            self._need(mobile)
            out.append(f'<source media="{mmedia}" type="image/webp" srcset="{self._srcset(mobile, "webp")}" sizes="{msizes}">')
            out.append(f'<source media="{mmedia}" type="image/jpeg" srcset="{self._srcset(mobile, "jpg")}" sizes="{msizes}">')
        out.append(f'<source type="image/webp" srcset="{self._srcset(slot, "webp")}" sizes="{sizes}">')
        out.append(f'<img src="/assets/img/{slot}-{fallback}.jpg" srcset="{self._srcset(slot, "jpg")}" sizes="{sizes}" '
                   f'width="{w}" height="{h}" alt="{_esc(alt)}"{load} decoding="async"{extra}>')
        out.append("</picture>")
        return Markup("".join(out))

    def _closest(self, slot, target):
        return min(self._need(slot)["widths"], key=lambda w: abs(w - target))

    # ------------------------------------------------------------------ menu
    # The menu, from data/menu-fallback.json (written by
    # tools/sync-menu-from-store.py from the public Square store and
    # content/menu.json). Cards carry the Square item id so the live sync can
    # update prices / sold-out in place.
    def menu_html(self):
        data = json.loads((self.root / "data" / "menu-fallback.json").read_text())
        cats = [c for c in data["categories"] if c["items"]]
        chips = "".join(f'<a class="chip" href="#{_cat_id(c["name"])}" data-chip="{_cat_id(c["name"])}">{_esc(c["name"])}</a>'
                        for c in cats)
        # Items hidden in content/menu.json: the live Square data must not add them back
        hidden = data.get("hidden") or []
        hidden_attr = f' data-hidden-ids="{_esc(" ".join(hidden))}"' if hidden else ""
        edit = edit_attr(editor_link("menu"), "Edit the menu items: names, notes, photos and order")
        out = [f'<nav class="chiprail" data-chip-rail aria-label="Menu categories"><div class="wrap chiprail__track" data-chip-track>{chips}</div></nav>',
               f'<div class="wrap menu-wrap"{edit}><div id="menu-root" data-menu-root data-menu-page{hidden_attr}>']
        for c in cats:
            cid = _cat_id(c["name"])
            out.append(f'<section class="menu-group menu-group--{c["style"]}" id="{cid}" data-cat-section aria-labelledby="{cid}-h">')
            out.append(f'<header class="cathead"><h2 class="cathead__name" id="{cid}-h">{_esc(c["name"])}</h2></header>')
            if c["style"] == "list":
                out.append('<ul class="menu-list">')
                for it in c["items"]:
                    name = it["name"] + (f" — {it['note']}" if it.get("note") else "")
                    out.append(f'<li class="menu-list__item" data-id="{_esc(it["id"])}"><span class="menu-list__name">{_esc(name)}</span>'
                               f'<span class="menu-list__price">${_esc(it["price"])}</span></li>')
                out.append("</ul></section>")
                continue
            out.append('<div class="menu-grid">')
            for it in c["items"]:
                slot = it.get("slot")
                has_pic = bool(slot and slot in self.manifest)
                sheet_img, small = None, False
                if has_pic:
                    ws = self.manifest[slot]["widths"]
                    sheet_img = f"/assets/img/{slot}-{min(ws, key=lambda w: abs(w - 960))}.jpg"
                    small = max(ws) < 900          # low-res source: the sheet shows it smaller, never stretched
                item = {k: it.get(k) for k in ("id", "kind", "name", "note", "price", "calories", "highlights", "base",
                                                "toppings", "ingredients", "macros", "allergens", "category_id") if it.get(k)}
                item["image"] = sheet_img
                if has_pic and small:
                    item["image_small"] = True
                media = (self.pic(slot, alt="", sizes="(max-width: 720px) 50vw, (max-width: 1100px) 33vw, 25vw")
                         if has_pic else '<img src="/assets/img/face.png" alt="" width="88" height="88" loading="lazy">')
                ph = "" if has_pic else " menu-card__media--ph"
                meta = f'<span class="menu-card__price">${_esc(it["price"])}</span>' if it.get("price") else ""
                if it.get("calories"):
                    meta += f'<span class="menu-card__cal">{it["calories"]} cal</span>'
                note = f'<span class="menu-card__note">{_esc(it["note"])}</span>' if it.get("note") else ""
                out.append(
                    f'<article class="menu-card" data-id="{_esc(it["id"])}" data-item="{_esc(json.dumps(item, ensure_ascii=False))}">'
                    f'<button class="menu-card__open" type="button" aria-label="{_esc(it["name"])} — details">'
                    f'<span class="menu-card__media{ph}">{media}</span>'
                    f'<span class="menu-card__body"><span class="menu-card__name">{_esc(it["name"])}</span>{note}'
                    f'<span class="menu-card__meta">{meta}</span></span></button></article>')
            out.append("</div></section>")
        out.append("</div></div>")
        return Markup("\n".join(out))

    # ------------------------------------------------------------------ albums
    # From data/albums.json (written by tools/build-albums.py from
    # content/albums/): each album says which page shows it ("page": day,
    # community or run-club). A Day at Layers shows cover tiles; Layers in
    # the Community and Layers Run Club show every photo of each album in a
    # grid (4 across, 2 on phones). Both open the same accessible viewer
    # (main.js initAlbums): arrows, keyboard, swipe, focus kept inside.
    def _albums(self, page):
        path = self.root / "data" / "albums.json"
        albums = json.loads(path.read_text()) if path.exists() else []
        return [a for a in albums if a.get("page", "day") == page]

    def album_photos(self, page, n):
        """The first n photos of the first album shown on a page (the latest
        run, for the homepage's Run Club section): [{src, small, w, h, alt}]."""
        albums = self._albums(page)
        return albums[0]["photos"][:n] if albums and n > 0 else []

    def _viewer(self, albums):
        data = [{"slug": a["slug"], "title": a["title"],
                 "photos": [{"src": p["src"], "small": p["small"], "w": p["w"], "h": p["h"], "alt": p["alt"]}
                            for p in a["photos"]]}
                for a in albums]
        return (
            f'<script type="application/json" id="albums-data">{script_json(data)}</script>\n'
            '<div id="album-viewer" class="viewer" role="dialog" aria-modal="true" aria-labelledby="viewer-title" hidden>'
            '<div class="viewer__top"><p id="viewer-title" class="viewer__title"></p>'
            '<p class="viewer__count" aria-live="polite"></p>'
            '<button class="viewer__close" type="button" data-viewer-close aria-label="Close album">'
            '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button></div>'
            '<figure class="viewer__stage"><picture><source type="image/webp"><img class="viewer__img" alt=""></picture>'
            '<figcaption class="sr-only" data-viewer-alt></figcaption></figure>'
            '<button class="viewer__nav viewer__nav--prev" type="button" data-viewer-prev aria-label="Previous photo">'
            '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 5 8 12 15 19"/></svg></button>'
            '<button class="viewer__nav viewer__nav--next" type="button" data-viewer-next aria-label="Next photo">'
            '<svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 5 16 12 9 19"/></svg></button>'
            '</div>')

    def albums_html(self, page="day", viewer=True):
        """Cover tiles (A Day at Layers); a tile opens its album in the viewer.
        viewer=False: the page's other albums bring the viewer (with_viewer_for)."""
        albums = self._albums(page)
        if not albums:
            return ""
        tiles = []
        for a in albums:
            ws = a["cover_widths"]
            srcset = lambda ext: ", ".join(f'{a["cover"]}-{w}.{ext} {w}w' for w in ws)  # noqa: E731
            sizes = "(max-width: 720px) 50vw, 33vw"
            # data-edit: a button can't hold the Edit button, so main.js puts
            # this album's into the viewer when the album is open (staff mode)
            edit = edit_attr(editor_link(f"albums/{a['slug']}"), f"Edit the album “{a['title']}”")
            tiles.append(
                f'<button class="ed-tile album-tile" type="button" data-album="{_esc(a["slug"])}"{edit} '
                f'aria-label="Open album: {_esc(a["title"])}, {a["count"]} photos">'
                f'<span class="ed-media"><picture><source type="image/webp" srcset="{srcset("webp")}" sizes="{sizes}">'
                f'<img src="{a["cover"]}-{ws[1]}.jpg" srcset="{srcset("jpg")}" sizes="{sizes}" width="{ws[1]}" height="{round(ws[1] * 1.25)}" '
                f'alt="" loading="lazy" decoding="async"></picture></span>'
                f'<span class="ed-label"><span class="ed-label__name">{_esc(a["title"])}</span>'
                f'<span class="album-tile__count">{a["count"]} photos</span></span></button>')
        # balanced rows: 5 albums -> 3 + 2, 6 -> 3 + 3, 7 -> 4 + 3 (short rows are centred)
        n = len(albums)
        cols = n if n <= 4 else 3 if n in (5, 6, 9) else 4
        return Markup(f'<div class="albums__grid" style="--album-cols:{cols}">{"".join(tiles)}</div>\n'
                      + (self._viewer(albums) if viewer else ""))

    def album_grids_html(self, page, heading="h2", with_viewer_for=()):
        """Every album shown on a page, each a heading and a grid of all its
        photos; a photo opens the viewer at that photo. with_viewer_for: the
        albums shown elsewhere on the page that open in the same viewer."""
        albums = self._albums(page)
        if not albums:
            return ""
        sizes = "(max-width: 720px) 50vw, 25vw"
        out = []
        for a in albums:
            edit = edit_attr(editor_link(f"albums/{a['slug']}"), f"Edit the album “{a['title']}”")
            hid = f"album-{a['slug']}"
            # "Layers × She Runs Berkeley": the partner's name stays on one line
            first, x, partner = a["title"].partition(" × ")
            title = f"{_esc(first)} × <span>{_esc(partner)}</span>" if x and len(partner) <= 20 else _esc(a["title"])
            cells = []
            for i, p in enumerate(a["photos"]):
                # One candidate per file: a photo no wider than the small size has only one.
                srcset = lambda ext, p=p: (f'{p["small"]}.{ext} 960w, ' if p["small"] != p["src"] else '') + f'{p["src"]}.{ext} {p["w"]}w'
                cells.append(
                    f'<li><button class="album-grid__photo" type="button" data-album="{_esc(a["slug"])}" '
                    f'data-album-index="{i}" aria-label="Open photo {i + 1} of {a["count"]}: {_esc(p["alt"])}">'
                    f'<picture><source type="image/webp" srcset="{srcset("webp")}" sizes="{sizes}">'
                    f'<img src="{p["small"]}.jpg" srcset="{srcset("jpg")}" sizes="{sizes}" '
                    f'width="{p["w"]}" height="{p["h"]}" alt="" loading="lazy" decoding="async"></picture></button></li>')
            out.append(
                f'<section class="album-grid" id="{_esc(hid)}" aria-labelledby="{_esc(hid)}-h"{edit}>'
                f'<div class="album-grid__head"><{heading} class="album-grid__title" id="{_esc(hid)}-h">{title}</{heading}>'
                f'<p class="album-grid__count">{a["count"]} photo{"s" if a["count"] != 1 else ""}</p></div>'
                f'<ul class="album-grid__photos" role="list">{"".join(cells)}</ul></section>')
        return Markup("\n".join(out) + "\n" + self._viewer(albums + [a for p in with_viewer_for for a in self._albums(p)]))

    # ------------------------------------------------------------------ pages
    def page_content(self, key):
        cfg = self.pages[key]
        src = cfg["content"]
        if src is None:
            return {"seo": cfg["seo"], "photos": {}}
        if src == "links":        # no SEO fields: the page is never indexed
            links = self.c["links"]
            return {**links, "photos": {}, "published": links["enabled"] is True,
                    "seo": {"title": links["heading"].strip() or self.c["site"]["business"]["name"],
                            "description": ""}}
        if src.startswith("custom-pages/"):
            # a page of her own: its Google title and description are optional
            # (empty: "<title> | Layers Superfood Bar", and the site's default)
            p = self.custom[src.split("/", 1)[1]]
            return {**p, "photos": {},
                    "seo": {"title": p["google_title"].strip()
                            or f"{p['title'].strip()} | {self.c['site']['business']['name']}",
                            "description": p["google_description"].strip()}}
        return self.c["pages"][src.split("/", 1)[1]] if src.startswith("pages/") else self.c[src]

    def published(self, key):
        cfg = self.pages[key]
        return cfg.get("published", True) and content_mod.page_published(self.page_content(key))

    def path_of(self, key):
        out = self.pages[key]["out"]
        return "/" if out == "index" else f"/{out}"

    def nav_links(self):
        """(header, drawer, footer) link lists: the site's own, then the
        published pages of her own that ask to be there (content.
        custom_page_links: at most MAX_MENU_PAGES in the main menu)."""
        links = content_mod.custom_page_links(list(self.custom.values()))
        menu = [(f"custom:{p['slug']}", f"/{p['slug']}", content_mod.menu_name(p)) for p in links["menu"]]
        footer = [(f"custom:{p['slug']}", f"/{p['slug']}", p["title"].strip()) for p in links["footer"]]
        return HEADER_LINKS + menu, DRAWER_LINKS + menu, FOOTER_LINKS + footer

    def sections_view(self, key, page):
        """A page's "More sections", ready for templates/partials/sections.html:
        [{type, s (its fields), n (its number, from 1), slots (its photos'
        slots, in order — content.section_photos), edit (the editor link),
        label (the Edit button's words)}]. A section of a kind the site
        doesn't know is left out (the validator reports it), and so are a
        photo without a picture and a Text section with nothing in it (added
        by mistake: the validator notes it, and it never stops an update)."""
        sections = page.get("sections") or []
        node = content_mod.SECTIONS
        slots = {}
        for p in content_mod.section_photos(content_mod.sections_prefix(key), sections):
            if str(p["photo"].get("image") or "").strip():
                slots.setdefault(p["section"], []).append({"slot": p["slot"], "alt": p["photo"].get("alt", "")})
        edit = editor_link(key)
        out = []
        for i, s in enumerate(sections):
            b = node.block_of(s)
            if b is None or (s["type"] == "text" and not content_mod.text_section_has_words(s)):
                continue
            out.append({"type": s["type"], "s": s, "n": i + 1, "slots": slots.get(i + 1, []), "edit": edit,
                        "label": f"Edit section {i + 1} ({b.label.lower()}) under More sections"})
        return out

    def _social_links(self):
        s = self.c["site"]["social"]
        out = []
        if s["instagram_handle"].strip():
            out.append(("Instagram", f"https://www.instagram.com/{s['instagram_handle'].strip().lstrip('@')}/"))
        for key, label in (("tiktok_url", "TikTok"), ("facebook_url", "Facebook"), ("yelp_url", "Yelp"),
                           ("google_url", "Google")):
            if s[key].strip():
                out.append((label, s[key].strip()))
        return out

    def _hero_image(self):
        """The homepage's first moving photo (the photo that stands for the site)."""
        slides = [s["slot"] for s in content_mod.home_slides(self.c["pages"]["home"]) if s["slot"] in self.manifest]
        if not slides:
            return f"{SITE_URL}/assets/img/face-mark.png"
        wide = slides[0].replace("home/slide-", "home/wide-")      # a shared link's picture is landscape
        top = wide if wide in self.manifest else slides[0]
        return f"{SITE_URL}/assets/img/{top}-{self._closest(top, 1280)}.jpg"

    def _share_image(self, top_slot=""):
        """The photo a shared link shows: a page of her own's top photo, else
        Business details › Photo for shared links, else the homepage's."""
        if top_slot and top_slot in self.manifest:
            return f"{SITE_URL}/assets/img/{top_slot}-{self._closest(top_slot, 1200)}.jpg"
        if self.c["site"]["seo"]["share_image"].strip() and "site/share" in self.manifest:
            return f"{SITE_URL}/assets/img/site/share-{self._closest('site/share', 1200)}.jpg"
        return self._hero_image()

    def _business_ld(self):
        """The shop itself, as search engines and AI answer engines read it."""
        b = self.c["site"]["business"]
        ld = {"@type": "Restaurant", "@id": f"{SITE_URL}/#business", "name": b["name"],
              "description": self.c["site"]["seo"]["default_description"].strip() or None,
              "servesCuisine": ["Smoothies", "Açaí bowls", "Superfood bowls", "Healthy food"],
              "address": {"@type": "PostalAddress", "streetAddress": b["street"], "addressLocality": b["city"],
                          "addressRegion": b["region"], "postalCode": b["postal_code"], "addressCountry": "US"},
              "geo": GEO,
              "areaServed": {"@type": "City", "name": b["city"]},
              "url": f"{SITE_URL}/", "menu": f"{SITE_URL}/menu", "hasMenu": {"@id": f"{SITE_URL}/menu#menu"},
              "logo": f"{SITE_URL}/assets/img/face-mark.png",
              "image": list(dict.fromkeys([self._share_image(), self._hero_image()])),
              "acceptsReservations": False,
              "sameAs": [url for _, url in self._social_links()],
              "potentialAction": {"@type": "OrderAction",
                                  "target": {"@type": "EntryPoint", "urlTemplate": self.square,
                                             "actionPlatform": ["https://schema.org/DesktopWebPlatform",
                                                                "https://schema.org/MobileWebPlatform"]},
                                  "deliveryMethod": "https://schema.org/OnSitePickup"}}
        prices = [float(it["price"]) for c in self._menu_categories() for it in c["items"]
                  if re.fullmatch(r"\d+(\.\d+)?", str(it.get("price", "")))]
        if prices:
            ld["priceRange"] = f"${min(prices):.0f}–${max(prices):.0f}"
        # no openingHours: the site doesn't publish hours (Google Maps has them)
        if self.hours_url:
            ld["hasMap"] = self.hours_url
        if b.get("public_email", "").strip():
            ld["email"] = b["public_email"].strip()
        if b.get("phone", "").strip():
            ld["telephone"] = b["phone"].strip()
        return {k: v for k, v in ld.items() if v not in (None, "", [])}

    def _menu_categories(self):
        """The menu's categories with the items hidden in the CMS left out."""
        if getattr(self, "_menu_cats", None) is None:
            data = json.loads((self.root / "data" / "menu-fallback.json").read_text())
            hidden = set(data.get("hidden") or [])
            self._menu_cats = [{**c, "items": [i for i in c["items"] if i.get("id") not in hidden]}
                               for c in data["categories"]]
        return [c for c in self._menu_cats if c["items"]]

    def _menu_ld(self):
        sections = []
        for c in self._menu_categories():
            items = []
            for it in c["items"]:
                mi = {"@type": "MenuItem", "name": it["name"]}
                desc = " · ".join(x for x in (it.get("note"), it.get("kind")) if x)
                if desc:
                    mi["description"] = desc
                if it.get("price"):
                    mi["offers"] = {"@type": "Offer", "price": str(it["price"]), "priceCurrency": "USD"}
                if it.get("calories"):
                    mi["nutrition"] = {"@type": "NutritionInformation", "calories": f"{it['calories']} calories"}
                items.append(mi)
            sections.append({"@type": "MenuSection", "name": c["name"], "hasMenuItem": items})
        return {"@type": "Menu", "@id": f"{SITE_URL}/menu#menu", "name": "Layers menu",
                "url": f"{SITE_URL}/menu", "hasMenuSection": sections}

    def _run_club_ld(self, url, page, desc, image):
        ev = {"@type": "Event", "@id": f"{url}#event", "name": page.get("title") or "Layers Run Club",
              "description": desc, "url": url, "image": image,
              "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
              "eventStatus": "https://schema.org/EventScheduled",
              "location": {"@id": f"{SITE_URL}/#business"}, "organizer": {"@id": f"{SITE_URL}/#business"}}
        facts = " ".join(f"{d.get('label', '')}: {d.get('value', '')}" for d in page.get("details", []))
        if re.search(r"\bfree\b", facts, re.I):
            ev["isAccessibleForFree"] = True
        day = re.search(r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)s?\b", facts)
        tm = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([AP])\.?M\b", facts, re.I)
        if day and tm:
            h = int(tm.group(1)) % 12 + (12 if tm.group(3).upper() == "P" else 0)
            ev["eventSchedule"] = {"@type": "Schedule", "byDay": f"https://schema.org/{day.group(1)}",
                                   "startTime": f"{h:02d}:{tm.group(2) or '00'}", "repeatFrequency": "P1W",
                                   "scheduleTimezone": "America/Los_Angeles"}
        return ev

    PAGE_TYPES = {"story": "AboutPage", "visit": "ContactPage", "community": "CollectionPage"}

    def _jsonld(self, key, page, url, description, image):
        """One linked graph per page: the shop, the website, this page and
        what the page is about (menu, FAQ answers, the weekly run, catering)."""
        seo_title = (page.get("seo") or {}).get("title", "") or ""
        name = seo_title.split(" | ")[0].strip() or self.c["site"]["business"]["name"]
        biz = {"@id": f"{SITE_URL}/#business"}
        web = {"@type": "WebSite", "@id": f"{SITE_URL}/#website", "url": f"{SITE_URL}/",
               "name": self.c["site"]["business"]["name"], "inLanguage": "en-US", "publisher": biz}
        wp = {"@type": self.PAGE_TYPES.get(key, "WebPage"), "@id": f"{url}#webpage", "url": url,
              "name": seo_title or name, "isPartOf": {"@id": web["@id"]}, "about": biz,
              "inLanguage": "en-US", "primaryImageOfPage": image}
        if description:
            wp["description"] = description
        graph = [self._business_ld(), web, wp]
        if key != "home":
            wp["breadcrumb"] = {"@id": f"{url}#breadcrumb"}
            graph.append({"@type": "BreadcrumbList", "@id": f"{url}#breadcrumb", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": f"{SITE_URL}/"},
                {"@type": "ListItem", "position": 2, "name": name, "item": url}]})
        if key == "visit":
            graph.append({"@type": "FAQPage", "@id": f"{url}#faq", "url": f"{url}#faq", "isPartOf": {"@id": wp["@id"]},
                          "name": self.c["faq"]["title"], "inLanguage": "en-US", "mainEntity": [
                              {"@type": "Question", "name": q["question"].strip(),
                               "acceptedAnswer": {"@type": "Answer", "text": plain_text(q["answer"])}}
                              for q in self.c["faq"].get("items", []) if q.get("question", "").strip()]})
        elif key == "menu":
            graph.append(self._menu_ld())
            wp["mainEntity"] = {"@id": f"{SITE_URL}/menu#menu"}
        elif key == "run-club":
            graph.append(self._run_club_ld(url, page, description, image))
            wp["mainEntity"] = {"@id": f"{url}#event"}
        elif key == "catering":
            graph.append({"@type": "Service", "@id": f"{url}#service", "serviceType": "Catering",
                          "name": page.get("title") or "Catering", "description": description, "url": url,
                          "provider": biz, "areaServed": {"@type": "City", "name": self.c["site"]["business"]["city"]}})
            wp["mainEntity"] = {"@id": f"{url}#service"}
        return Markup(script_json({"@context": "https://schema.org", "@graph": graph}))

    def brand_colours(self):
        """[{token, name, use, hex}] for the /brand swatches, from the CSS tokens."""
        css = self.root / "public" / "assets" / "css" / "styles.css"
        if not css.is_file():                  # a content-only copy (tests): the code's own stylesheet
            css = ROOT / "public" / "assets" / "css" / "styles.css"
        m = re.search(r":root\s*\{(.*?)\}", css.read_text(encoding="utf-8"), re.S)
        tokens = dict(re.findall(r"--([\w-]+)\s*:\s*(#[0-9A-Fa-f]{6})\b", m.group(1) if m else ""))
        missing = [t for t, _, _ in BRAND_COLOURS if t not in tokens]
        if missing:
            raise BuildError(f"The brand kit needs the colour token(s) {', '.join(missing)} at the top of "
                             "styles.css. This is a developer problem, not your content.")
        return [{"token": t, "name": n, "use": u, "hex": tokens[t].upper()} for t, n, u in BRAND_COLOURS]

    def versioned(self, url):
        """A stylesheet or script address that changes whenever the file does.
        Browsers keep these files for a while (10 minutes on GitHub Pages), so
        without it a visitor could get a new page with the old styles."""
        rel = pathlib.Path("public") / url.lstrip("/")
        f = self.root / rel if (self.root / rel).is_file() else ROOT / rel
        return f"{url}?v={hashlib.sha256(f.read_bytes()).hexdigest()[:10]}"

    def png_size(self, url):
        """(width, height) of a PNG under public/ ("/assets/img/x.png"), read from its header."""
        rel = pathlib.Path("public") / url.lstrip("/")
        f = self.root / rel if (self.root / rel).is_file() else ROOT / rel
        head = f.read_bytes()[:24]
        if head[:8] != b"\x89PNG\r\n\x1a\n":
            raise BuildError(f"{url} isn't a PNG file. This is a developer problem, not your content.")
        return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")

    def qr_codes(self):
        """The print QR codes (tools/qr.py writes the files): name, label, use, url, files."""
        return [{"name": name, "label": qr.CODES[name][0], "use": qr.CODES[name][1], "url": url,
                 "svg": f"/assets/qr/{name}.svg", "png": f"/assets/qr/{name}.png"}
                for name, url in qr.targets(self.c).items()]

    def instagram_doc(self):
        if self._instagram is None:
            self._instagram = instagram.load(self.c, self.root)
        return self._instagram

    def feature_context(self):
        """Date-filtered views of the new-feature content, for the templates."""
        t, c = self.today, self.c
        ann = c["announcement"]
        ig = c["instagram"]
        handle = c["site"]["social"]["instagram_handle"].strip().lstrip("@")
        active = [s for s in c["specials"] if s["published"] and s["name"].strip()
                  and hours.in_window(t, s["starts"], s["ends"])]
        msg = ann["message"].strip()
        return {
            "announcement_active": ann if (ann["enabled"] and msg
                                           and hours.in_window(t, ann["starts"], ann["ends"])) else None,
            # remembers a dismissal per message: a new message shows again
            "announcement_key": hashlib.sha256(f"{msg}|{ann['link_url'].strip()}".encode()).hexdigest()[:12],
            "specials_active": active,
            "specials_home": [s for s in active if s["show_on_home"]],
            "specials_menu": [s for s in active if s["show_on_menu"]],
            "events_upcoming": sorted((e for e in c["events"] if e["published"] and e["title"].strip()
                                       and (d := hours.parse_date(e["date"])) and d >= t),
                                      key=lambda e: (e["date"], e["start_time"])),
            "instagram_on": ig["enabled"] is True,
            "instagram_posts": self.instagram_doc()["posts"] if ig["enabled"] else [],
            "instagram_handle": handle,
            "instagram_url": f"https://www.instagram.com/{handle}/" if handle else "",
        }

    def locations(self):
        """"Visit Layers": the published locations in Position order (then by
        name), each with its address line, Google Maps links and photo slot."""
        out = []
        for loc in sorted(self.c.get("locations", []), key=lambda x: (x["order"], x["name"].strip().casefold())):
            if not loc["published"] or not loc["name"].strip():
                continue
            address = f"{loc['street']}, {loc['city']}, {loc['region']} {loc['postal_code']}"
            slot = f"locations/{loc['slug']}"
            out.append({**loc, "address": address,
                        "slot": slot if loc["image"].strip() and slot in self.manifest else "",
                        "hours_link": loc["hours_url"].strip() or self.hours_url,
                        "details_link": loc["details_url"].strip() or "/visit",
                        "directions": "https://www.google.com/maps/dir/?api=1&destination="
                                      + urllib.parse.quote_plus(address, safe=",")})
        return out

    def context(self, key):
        cfg = {**CONFIG_DEFAULTS, **self.pages[key]}
        page = self.page_content(key)
        src = cfg["content"] or ""
        header_links, drawer_links, footer_links = self.nav_links()
        b = self.c["site"]["business"]
        address = f"{b['street']}, {b['city']}, {b['region']} {b['postal_code']}"
        ctx = dict(self.c)
        ctx.update(self.feature_context())
        if cfg["tool"]:            # staff tools: no customer announcement above their own header
            ctx["announcement_active"] = None
        top_slot = (content_mod.sections_prefix(src) + "_top"
                    if src.startswith("custom-pages/") and page["photo"]["image"].strip() else "")
        ctx.update(
            page=page, seo=page["seo"], cfg=cfg, today=self.today,
            canonical=f"{SITE_URL}{self.path_of(key)}",
            share_image=self._share_image(top_slot),
            hours_url=self.hours_url,
            locations=self.locations(),
            run_club=self.c["pages"]["run-club"],
            preloads=[{"href": f"/assets/img/{slot}-{self._closest(slot, w)}.webp",
                       "srcset": self._srcset(slot, "webp"), "sizes": sizes, "media": media}
                      for slot, w, sizes, media in cfg["preload"]],
            jsonld="" if cfg["noindex"] else self._jsonld(
                key, page, f"{SITE_URL}{self.path_of(key)}",
                (page.get("seo") or {}).get("description", "").strip()
                or self.c["site"]["seo"]["default_description"].strip(),
                self._share_image(top_slot)),
            # the beacon's settings as a JS string, and the hosts it may run on
            analytics_beacon=Markup(script_json(json.dumps(
                {"token": self.c["site"]["analytics"]["cloudflare_web_analytics_token"].strip()}))),
            analytics_hosts=Markup(script_json(list(PRODUCTION_HOSTS))),
            header_links=header_links, drawer_links=drawer_links, footer_links=footer_links,
            drawer_sub=DRAWER_SUB, section_tabs=section_tabs(cfg["nav"]),
            next_links=NEXT_LINKS.get(cfg["nav"], []) if not cfg["noindex"] else [],
            # the main menu with pages of her own in it needs the phone menu sooner (styles.css)
            header_more=header_more([label for _, _, label in header_links[len(HEADER_LINKS):]]),
            # staff mode (main.js): this page's own screen in the editor ("Edit
            # this page"), its "More sections", and a page of her own's top photo
            edit_page=editor_link(src) if src else "",
            more_sections=self.sections_view(src, page) if "sections" in page else [],
            parts=self.parts_of(key),
            moved_to=self.moved_to(key),
            home_layout=content_mod.home_layout(page) if key == "home" else [],
            # the moving photos at the top of the homepage that have been built
            home_slides=[x for x in content_mod.home_slides(page) if x["slot"] in self.manifest and x["wide"] in self.manifest] if key == "home" else [],
            top_slot=top_slot,
            # /edit's "Worth a look": [{where, field, message, edit (its screen in the editor, or "")}]
            notes=[{**n, "edit": self.note_link(n)} for n in self.notes] if key == "edit" else [],
            social_links=self._social_links(),
            delivery_links=[(name, self.c["site"]["ordering"][k].strip()) for k, name in DELIVERY
                            if self.c["site"]["ordering"][k].strip()],
            qr_codes=self.qr_codes(),
            directions_url="https://www.google.com/maps/dir/?api=1&destination="
                           + urllib.parse.quote_plus(address, safe=","),
        )
        return ctx

    def parts_of(self, key):
        """{key: its content, editor screen and "More sections"} for the
        content shown as a part of this page (PAGE_CONFIG part_of)."""
        out = {}
        for k, cfg in self.pages.items():
            if cfg.get("part_of", ("",))[0] == key:
                page = self.page_content(k)
                out[k] = {"page": page, "anchor": cfg["part_of"][1], "edit_page": editor_link(cfg["content"]),
                          "more_sections": self.sections_view(cfg["content"], page)}
        return out

    def moved_to(self, key):
        """Where a part's own old address forwards to ("" for a real page)."""
        part = self.pages[key].get("part_of")
        return f"{self.path_of(part[0])}#{part[1]}" if part else ""

    def note_link(self, problem):
        """The editor screen a validation problem is about ("" when it isn't
        about a content file: a build step, the Instagram feed)."""
        f = str(problem.get("file") or "")
        if not (f.startswith("content/") and f.endswith(".json")):
            return ""
        try:
            return editor_link(f[len("content/"):-len(".json")])
        except KeyError:
            return ""

    def render(self, key):
        try:
            return self.env.get_template(f"pages/{self.pages[key]['template']}.html").render(self.context(key))
        except jinja2.UndefinedError as e:
            raise BuildError(f"The {key} page uses something the content doesn't have ({e}). "
                             "This is a template problem, not your content — ask the developer.") from None

    def render_all(self):
        """{key: html or None (unpublished)} — everything in memory, nothing written yet."""
        return {key: (self.render(key) if self.published(key) else None) for key in self.pages}


def dest_for(out_dir, key, pages=PAGE_CONFIG):
    """Where a page is written. pages: the site's pages (Site.pages, which
    adds the pages of her own to PAGE_CONFIG)."""
    out = pages[key]["out"]
    return out_dir / f"{out}.html" if out in ("index", "404") else out_dir / out / "index.html"


# The body class a page of her own carries: how write_pages recognises a
# folder it wrote for one, so a deleted page's folder can be removed.
CUSTOM_MARK = f'<body class="{CUSTOM_CONFIG["body"]}'


def write_pages(site, rendered, out_dir):
    """Write rendered pages, unpublish drafts, then sitemap.xml + robots.txt.

    A page of her own that was deleted in the CMS has no entry any more, so
    its old folder is found by what's in it: a folder this build doesn't
    write, whose index.html is a page of her own (CUSTOM_MARK), is removed.
    Nothing else in out_dir is ever touched."""
    out_dir = pathlib.Path(out_dir)
    written = []
    outs = {cfg["out"] for cfg in site.pages.values()}
    for d in sorted(out_dir.iterdir()) if out_dir.is_dir() else []:
        f = d / "index.html"
        if d.is_dir() and d.name not in outs and f.is_file() and CUSTOM_MARK in f.read_text(
                encoding="utf-8", errors="replace"):
            for x in d.iterdir():
                x.unlink()
            d.rmdir()
    for key, html in rendered.items():
        dest = dest_for(out_dir, key, site.pages)
        if html is None:
            stale = dest.parent if dest.name == "index.html" and dest.parent != out_dir else None
            if stale and stale.is_dir():            # unpublish a page that was turned off
                for f in stale.iterdir():
                    f.unlink()
                stale.rmdir()
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html, encoding="utf-8")
        written.append(dest)
    urls = sorted(SITE_URL + site.path_of(k) for k, html in rendered.items()
                  if html is not None and not site.pages[k].get("noindex"))
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n")
    # the old addresses of pages that are parts of another one now (Cloudflare
    # Pages; elsewhere templates/pages/moved.html forwards the visitor)
    (out_dir / "_redirects").write_text("".join(
        f"{site.path_of(k)} {site.moved_to(k)} 301\n" for k in rendered if site.moved_to(k)))
    (out_dir / "llms.txt").write_text(llms_txt(site, rendered), encoding="utf-8")
    return written, urls


def llms_txt(site, rendered):
    """/llms.txt: the shop's facts, its public pages and its FAQ in plain
    Markdown, for AI assistants that answer questions about places
    (llmstxt.org). Built from the same content as the pages."""
    c = site.c
    b = c["site"]["business"]
    address = f"{b['street']}, {b['city']}, {b['region']} {b['postal_code']}"
    run = c["pages"]["run-club"]
    out = [f"# {b['name']}", "", f"> {c['site']['seo']['default_description'].strip()}", "",
           f"- Address: {address}" + (f" ({b['cross_streets'].strip()})" if b.get("cross_streets", "").strip() else ""),
           f"- Order ahead for pickup: {site.square}"]
    if site.hours_url:
        out.append(f"- Opening hours: kept up to date on Google Maps, {site.hours_url}")
    if b.get("public_email", "").strip():
        out.append(f"- Email: {b['public_email'].strip()}")
    for label, url in site._social_links():
        out.append(f"- {label}: {url}")
    if run.get("details"):
        out.append(f"- {run.get('title') or 'Run club'}: "
                   + "; ".join(f"{d['label']}: {d['value']}" for d in run["details"]))
    out += ["", "## Pages", ""]
    for k, html in rendered.items():
        if html is None or site.pages[k].get("noindex"):
            continue
        seo = site.page_content(k).get("seo") or {}
        title = (seo.get("title") or k).split(" | ")[0].strip()
        desc = (seo.get("description") or "").strip()
        out.append(f"- [{title}]({SITE_URL}{site.path_of(k)})" + (f": {desc}" if desc else ""))
    cats = site._menu_categories()
    if cats:
        out += ["", "## Menu", "", "Prices in US dollars at the time of the last site update; "
                f"current prices are on the order page ({site.square}).", ""]
        for cat in cats:
            out.append(f"### {cat['name']}")
            for it in cat["items"]:
                extra = " — ".join(x for x in (it.get("note"), f"${it['price']}" if it.get("price") else "") if x)
                out.append(f"- {it['name']}" + (f" — {extra}" if extra else ""))
            out.append("")
    faq = [q for q in c["faq"].get("items", []) if q.get("question", "").strip()]
    if faq:
        out += ["## Frequently asked questions", ""]
        for q in faq:
            out += [f"### {q['question'].strip()}", plain_text(q["answer"]), ""]
    return "\n".join(out).rstrip() + "\n"


def main():
    """Pages only (tools/build.py runs this after the menu, photos and albums)."""
    import validate_content
    problems = validate_content.validate(ROOT)
    errors = [p for p in problems if p["level"] == "error"]
    if errors:
        print(validate_content.format_problems(errors))
        sys.exit(1)
    try:
        site = Site()
        site.notes = validate_content.split_problems(problems)[1]      # /edit's "Worth a look"
        rendered = site.render_all()
    except BuildError as e:
        sys.exit(f"error: {e}")
    written, urls = write_pages(site, rendered, ROOT / "public")
    for key, html in rendered.items():
        state = "unpublished" if html is None else str(dest_for(ROOT / "public", key, site.pages).relative_to(ROOT))
        print(f"  {key:12s} {state}")
    print(f"\n{len(written)} pages built (+ sitemap.xml with {len(urls)} URLs, robots.txt, llms.txt).")


if __name__ == "__main__":
    main()
