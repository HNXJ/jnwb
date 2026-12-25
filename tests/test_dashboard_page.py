"""
tests/test_dashboard_page.py -- The dashboard template, its renderer and the data contract agree.

scripts/dashboard/app.js fills scripts/dashboard/index.html from data.json. These checks run
without a browser: the fixture validates against data.schema.json; every data-slot in the
template resolves in the fixture or is a derived slot the renderer computes; every element id
the renderer queries exists in the template; and every tab or card target names a section.
"""
import functools
import importlib
import json
import os
import re
import sys
import threading
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = ROOT / "scripts" / "dashboard"
TEMPLATE = DASHBOARD / "index.html"
SCHEMA = DASHBOARD / "data.schema.json"
RENDERER = DASHBOARD / "app.js"
FIXTURE = ROOT / "tests" / "fixtures" / "dashboard_data.json"

_ID_CALLS = (
    re.compile(r"""getElementById\(\s*['"]([A-Za-z0-9_-]+)['"]\s*\)"""),
    re.compile(r"""querySelector(?:All)?\(\s*['"]#([A-Za-z0-9_-]+)['"]\s*\)"""),
)


class _Template(HTMLParser):
    """Collects the attributes the renderer reads from the template."""

    def __init__(self):
        super().__init__()
        self.slots = []
        self.ids = []
        self.sections = []
        self.targets = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        for name in ("data-slot", "data-slot-href"):
            if name in attr:
                self.slots.append(attr[name] or "")
        if attr.get("id"):
            self.ids.append(attr["id"])
            if tag == "section":
                self.sections.append(attr["id"])
        for name in ("aria-controls", "data-target"):
            if name in attr:
                self.targets.append(attr[name] or "")


def _template():
    parser = _Template()
    parser.feed(TEMPLATE.read_text(encoding="utf-8"))
    return parser


def _lookup(data, path):
    node = data
    for key in path.split("."):
        if not isinstance(node, dict) or node.get(key) is None:
            return None
        node = node[key]
    return node


def _derived_names():
    """The slots the renderer computes itself: the keys of its DERIVED map."""
    source = RENDERER.read_text(encoding="utf-8")
    block = re.search(r"(?:var|const) DERIVED = \{(.*?)\};", source, re.S)
    assert block, "app.js has no DERIVED map"
    names = re.findall(r"'([a-z_.]+)'\s*:", block.group(1))
    assert names, "the DERIVED map names no slots"
    return set(names)


def test_fixture_validates_against_schema():
    import jsonschema

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    errors = sorted(
        jsonschema.Draft202012Validator(schema).iter_errors(data),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    assert not errors, [
        f"{'/'.join(str(part) for part in error.absolute_path)}: {error.message}"
        for error in errors
    ]


def test_every_template_slot_resolves_or_is_derived():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    slots = _template().slots
    assert slots, "template has no data-slot or data-slot-href attributes"
    derived = _derived_names()
    unresolved = sorted({
        slot for slot in slots
        if slot not in derived and _lookup(data, slot) is None
    })
    assert not unresolved, f"slots neither in the fixture nor derived by app.js: {unresolved}"


def test_every_element_id_the_renderer_queries_is_in_the_template():
    source = RENDERER.read_text(encoding="utf-8")
    queried = set()
    for pattern in _ID_CALLS:
        queried.update(pattern.findall(source))
    assert queried, "app.js queries no element id literal"
    missing = sorted(queried - set(_template().ids))
    assert not missing, f"app.js queries ids the template lacks: {missing}"


def test_tab_and_card_targets_name_a_section():
    template = _template()
    assert template.targets, "template has no aria-controls or data-target attributes"
    unknown = sorted(set(template.targets) - set(template.sections))
    assert not unknown, f"tab or card targets without a section: {unknown}"


class _Events(HTMLParser):
    """The template as events in document order: ("start", tag, attrs), ("end", tag, {}) and
    ("text", "", {"data": text})."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events = []

    def handle_starttag(self, tag, attrs):
        self.events.append(("start", tag, dict(attrs)))

    def handle_endtag(self, tag):
        self.events.append(("end", tag, {}))

    def handle_data(self, data):
        self.events.append(("text", "", {"data": data}))


def _events():
    parser = _Events()
    parser.feed(TEMPLATE.read_text(encoding="utf-8"))
    return parser.events


def _openscope_section(events):
    """The indices of the OpenScope block's start and its matching closing tag."""
    begin = next(i for i, (kind, tag, attrs) in enumerate(events)
                 if kind == "start" and attrs.get("id") == "openscope-glo")
    target_tag = events[begin][1]
    depth = 0
    for i in range(begin, len(events)):
        if events[i][:2] == ("start", target_tag):
            depth += 1
        elif events[i][:2] == ("end", target_tag):
            depth -= 1
            if depth == 0:
                return begin, i
    raise AssertionError("unclosed openscope-glo element")


def test_the_openscope_tab_is_a_tab_button_for_its_section():
    events = _events()
    nav = next(i for i, (kind, tag, attrs) in enumerate(events)
               if kind == "start" and tag == "nav" and "tabs" in (attrs.get("class") or "").split())
    nav_end = next(i for i in range(nav + 1, len(events)) if events[i][:2] == ("end", "nav"))
    tab_buttons = [attrs for kind, tag, attrs in events[nav:nav_end]
                   if kind == "start" and tag == "button" and attrs.get("role") == "tab"]
    assert [b.get("aria-controls") for b in tab_buttons] == [
        "overview", "releases", "validation", "performance", "api", "figures"
    ]
    assert TEMPLATE.read_text(encoding="utf-8").count('id="openscope-glo"') == 1
    v_begin, v_end = _section_bounds(events, "validation")
    o_begin, o_end = _openscope_section(events)
    assert v_begin < o_begin < o_end < v_end, "openscope-glo must sit inside validation"


def test_the_openscope_section_holds_its_subsections_in_order():
    events = _events()
    begin, end = _openscope_section(events)
    markers, heading = [], None
    for kind, tag, attrs in events[begin:end]:
        if kind == "start" and tag == "h3":
            heading = ""
        elif kind == "text" and heading is not None:
            heading += attrs["data"]
        elif kind == "end" and tag == "h3":
            markers.append(heading.strip())
            heading = None
        elif kind == "start" and "showcase-group" in (attrs.get("class") or "").split():
            markers.append("group:" + attrs["id"])
    assert markers == [
        "Published findings", "group:showcase-published",
        "Exploratory results", "group:showcase-exploratory",
        "Verified findings", "group:showcase-verified",
        "Related reproductions",
    ]


def test_the_renderer_fills_the_groups_and_says_when_no_record_exists():
    source = RENDERER.read_text(encoding="utf-8")
    assert "No showcase records yet" in source, "the tab must say when no record exists"
    for name in ("showcase-status", "showcase-published", "showcase-exploratory", "showcase-verified"):
        assert f"'{name}'" in source, f"the renderer must fill {name}"
    assert "renderFigures(data);" in source and "renderShowcases(data);" in source
    assert source.index("renderFigures(data);") < source.index("renderShowcases(data);"), (
        "renderFigures resets the theme list, so the showcase figures must be added after it")
    assert source.count("figureImages.push(") >= 2, "showcase figures must join the theme swap"


def _fixture_showcase_entry():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["showcases"]["entries"][0]


def test_the_page_renders_every_replication_field_of_the_fixture():
    replications = _fixture_showcase_entry()["replications"]
    fields = sorted({key for row in replications for key in row})
    assert fields, "the fixture must hold replications"
    source = RENDERER.read_text(encoding="utf-8")
    missing = [key for key in fields if f"row.{key}" not in source]
    assert not missing, f"the renderer does not read these replication fields: {missing}"


def test_the_page_renders_the_origin_line():
    origin = _fixture_showcase_entry()["origin"]
    assert sorted(origin) == ["author", "issue", "kind"]
    source = RENDERER.read_text(encoding="utf-8")
    assert "'Origin: '" in source, "each card must label its origin line"
    for key in sorted(origin):
        assert f"origin.{key}" in source, f"the origin line must read origin.{key}"


def test_the_validations_panel_renders_every_card():
    cards = json.loads(FIXTURE.read_text(encoding="utf-8"))["validations"]
    assert cards, "the fixture must hold validation cards"
    shown = ("title", "path", "commit", "sha256", "fields", "html", "recorded_commit", "evidence_class")
    carried = {key for card in cards for key in card} - {"id", "section"}
    assert carried <= set(shown), f"cards carry fields the panel does not show: {carried - set(shown)}"
    source = RENDERER.read_text(encoding="utf-8")
    assert "renderValidations(data);" in source, "render() must call renderValidations"
    assert "document.getElementById('validation-table')" in source, "the panel container"
    assert "lookup(data, 'validations')" in source, "the panel reads the validations section"
    assert "Array.isArray(cards) ? cards : null" in source, "the table gets every card as a row"
    for key in shown:
        assert f"card.{key}" in source or f"c.{key}" in source or f"field('{key}')" in source, (
            f"the panel must read card.{key}")


# ---- validation index, pages and verdict chips --------------------------------------------

VERDICT_CLASSES = ("reproduced", "reproduced (conditional)", "mixed", "in progress",
                   "not started", "failed")
VERDICT_SLUGS = ("reproduced", "reproduced-conditional", "mixed", "in-progress", "not-started",
                 "failed")


def _section_bounds(events, name):
    """The indices of the named section's start and its closing tag."""
    begin = next(i for i, (kind, tag, attrs) in enumerate(events)
                 if kind == "start" and tag == "section" and attrs.get("id") == name)
    end = next(i for i in range(begin + 1, len(events)) if events[i][:2] == ("end", "section"))
    return begin, end


def test_the_validation_tab_holds_the_index_and_the_pages():
    events = _events()
    begin, end = _section_bounds(events, "validation")
    inside = {attrs.get("id") for kind, tag, attrs in events[begin:end] if kind == "start"}
    for name in ("validation-index", "validation-index-search", "validation-index-table",
                 "validation-pages"):
        assert name in inside, f"{name} must sit in the validation tab"


def _style():
    match = re.search(r"<style>(.*?)</style>", TEMPLATE.read_text(encoding="utf-8"), re.S)
    assert match, "the template has no style block"
    return match.group(1)


def test_every_verdict_chip_takes_its_colour_from_the_theme_tokens():
    style = _style()
    for slug in VERDICT_SLUGS:
        rule = re.search(rf"\.chip-{slug}(?![\w-])[^{{]*\{{([^}}]*)\}}", style)
        assert rule, f"no chip style for {slug}"
        assert "var(--" in rule.group(1), f"chip-{slug} takes a fixed colour, not a theme token"
    assert "prefers-color-scheme: dark" in style and 'data-theme="dark"' in style, (
        "the chips need the dark theme the tokens define")


def test_the_renderer_names_every_verdict_class_and_reads_the_deferred_rows():
    source = RENDERER.read_text(encoding="utf-8")
    for label in VERDICT_CLASSES:
        assert f"'{label}'" in source, f"the page does not name the verdict {label!r}"
    assert "lookup(data, 'deferred')" in source, "the index reads the deferred section"


def test_the_renderer_builds_the_index_and_the_pages_and_shows_each_label():
    source = RENDERER.read_text(encoding="utf-8")
    assert "renderValidationIndex(data);" in source and "renderValidationPages(data);" in source
    assert "row.label" in source, "the replication table must show the dashboard label"


# ---- every route, in Chromium, in light and dark ----------------------------------------

REQUIRE_BROWSER = "JNWB_REQUIRE_BROWSER"
#: The pinned Plotly CDN address. Its requests are set aside: a machine without network access
#: cannot load it, and the page then shows its "Chart unavailable" note without an error of its own.
PLOTLY_URL = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/"


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """The dashboard built into a temporary directory by the builder the workflow runs."""
    override = os.environ.get("JNWB_DASHBOARD_SITE")
    if override:
        return Path(override)
    if str(ROOT) not in sys.path:
        sys.path.append(str(ROOT))  # needed: the installed-wheel run clears pythonpath
    out = tmp_path_factory.mktemp("browser") / "site"
    importlib.import_module("scripts.build_dashboard").write_dashboard(out)
    return out


@pytest.fixture(scope="module")
def base_url(site):
    """The built site served over HTTP: the page fetches data.json, which file:// does not allow."""
    handler = functools.partial(_QuietHandler, directory=str(site))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    manager = sync_api.sync_playwright().start()
    try:
        chromium = manager.chromium.launch()
    except sync_api.Error as exc:
        manager.stop()
        reason = str(exc).strip().splitlines()[0]
        if os.environ.get(REQUIRE_BROWSER):
            pytest.fail(f"{REQUIRE_BROWSER} is set and Chromium cannot launch: {reason}")
        pytest.skip(f"Chromium cannot launch: {reason}")
    yield chromium
    chromium.close()
    manager.stop()


def _routes(site):
    """Every tab, the first validation page and the first deferred row, each with the heading
    that must be visible on it. The names come from the built data and the template."""
    data = json.loads((site / "data.json").read_text(encoding="utf-8"))
    entry = data["showcases"]["entries"][0]["id"]
    deferred = data["deferred"][0]["id"]
    tabs = [attrs["aria-controls"] for kind, tag, attrs in _events()
            if kind == "start" and tag == "button" and attrs.get("role") == "tab"]
    assert tabs, "the template names no tab"
    routes = [(tab, f"#{tab} h2") for tab in tabs]
    routes.append((f"validation/{entry}", f'article.validation-page[data-page="{entry}"] h5'))
    routes.append((f"validation/{deferred}", f'article.validation-page[data-page="{deferred}"] h3'))
    return routes


def _collect(page, problems):
    """Records what the page reports: uncaught errors, console errors and failed requests, except
    the Plotly CDN address (see PLOTLY_URL)."""
    page.on("pageerror", lambda exc: problems.append(f"page error: {exc}"))

    def on_console(msg):
        location = msg.location.get("url", "")
        if msg.type == "error" and not location.startswith(PLOTLY_URL):
            problems.append(f"console error: {msg.text} ({location})")

    def on_failed(request):
        if not request.url.startswith(PLOTLY_URL):
            problems.append(f"request failed: {request.url} ({request.failure})")

    page.on("console", on_console)
    page.on("requestfailed", on_failed)


def test_the_replication_table_shows_the_three_verdicts_beside_the_record_verdict():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    axes = schema["$defs"]["showcase"]["properties"]["replications"]["items"]["properties"]
    for axis in ("paper", "library", "methods"):
        assert axis in axes, f"the contract must declare {axis}"
    source = RENDERER.read_text(encoding="utf-8")
    for axis in ("row.paper", "row.library", "row.methods"):
        assert axis in source, f"the renderer does not read {axis}"
    template = TEMPLATE.read_text(encoding="utf-8")
    assert "paper, a library and a methods verdict" in template, \
        "the lede must say each replication shows the three verdicts"


TRANSIENT = (
    re.compile(r"request failed: \S+ \(net::ERR_[A-Z_]+\)"),
    re.compile(r"console error: Failed to load resource: net::ERR_[A-Z_]+ \(\S+\)"),
)


def _is_transient(problem):
    """A load that failed with a net::ERR_* error: the request failure, or the console line Chromium
    writes for it. An HTTP status is not transient."""
    return any(pattern.fullmatch(problem) for pattern in TRANSIENT)


def _render_route(browser, base_url, route, heading, scheme):
    """Loads one route in one colour scheme. Returns its problems and the body background."""
    sync_api = pytest.importorskip("playwright.sync_api")
    found = []
    context = browser.new_context(color_scheme=scheme)
    try:
        page = context.new_page()
        _collect(page, found)
        try:
            page.goto(f"{base_url}/index.html#{route}", wait_until="networkidle")
            page.locator(heading).first.wait_for(state="visible", timeout=10000)
        except sync_api.Error as exc:
            found.append(f"{heading!r} is not visible: {str(exc).splitlines()[0]}")
        background = page.evaluate("getComputedStyle(document.body).backgroundColor")
    finally:
        context.close()
    return found, background


def test_every_route_renders_in_light_and_dark_without_errors(browser, base_url, site):
    routes = _routes(site)
    checked, problems = [], []
    for route, heading in routes:
        backgrounds = {}
        for scheme in ("light", "dark"):
            label = f"#{route} ({scheme})"
            found, backgrounds[scheme] = _render_route(browser, base_url, route, heading, scheme)
            if found and all(_is_transient(problem) for problem in found):
                # A load that failed with net::ERR_* is rendered once more; an HTTP status is not.
                retry = _render_route(browser, base_url, route, heading, scheme)
                found, backgrounds[scheme] = retry
            problems.extend(f"{label}: {problem}" for problem in found)
            checked.append(label)
        if backgrounds["light"] == backgrounds["dark"]:
            problems.append(f"#{route}: the body background is {backgrounds['light']} in both "
                            "light and dark")
    assert len(checked) == 2 * len(routes), checked
    assert not problems, "\n".join(problems)


#: An image every route requests on load. The figures load lazily, so whether a figure is requested
#: before a route's check ends depends on the viewport and the timing.
LOGO = "jnwb-logo.png"


class _FaultyBrowser:
    """The browser fixture with the logo's requests answered by a fault. "abort" fails the first
    request for LOGO with net::ERR_CONNECTION_RESET and lets the later ones through; "404" answers
    every request for it with HTTP 404. Counts the contexts opened, so a retry shows."""

    def __init__(self, browser, fault):
        self._browser = browser
        self._fault = fault
        self.contexts = 0
        self.faults = 0

    def new_context(self, **kwargs):
        context = self._browser.new_context(**kwargs)
        self.contexts += 1

        def answer(route):
            if self._fault == "404":
                self.faults += 1
                route.fulfill(status=404, body="")
            elif self.faults == 0:
                self.faults += 1
                route.abort("connectionreset")
            else:
                route.continue_()

        context.route(f"**/assets/{LOGO}", answer)
        return context


def test_a_transient_asset_abort_is_retried_once(browser, base_url, site):
    faulty = _FaultyBrowser(browser, "abort")
    test_every_route_renders_in_light_and_dark_without_errors(faulty, base_url, site)
    assert faulty.faults == 1, "the fixture must abort one asset request"
    assert faulty.contexts == 2 * len(_routes(site)) + 1, "the aborted load must be retried once"


def test_a_missing_asset_still_fails_on_its_404(browser, base_url, site):
    faulty = _FaultyBrowser(browser, "404")
    with pytest.raises(AssertionError, match=r"status of 404 .*assets/" + re.escape(LOGO)):
        test_every_route_renders_in_light_and_dark_without_errors(faulty, base_url, site)
    assert faulty.faults >= 1, "the fixture must answer an asset request with a 404"
    assert faulty.contexts == 2 * len(_routes(site)), "a 404 must not be retried"


def test_the_renderer_reads_the_related_section_and_links_through_the_url_check():
    source = RENDERER.read_text(encoding="utf-8")
    assert "lookup(data, 'related')" in source, "the OpenScope GLO tab reads the related section"
    assert "renderRelated(data);" in source
    body = source[source.index("function renderRelated"):source.index("// ---- validations: index")]
    assert "setHref(anchor, link.url)" in body, "a related link goes through the URL check"
    assert 'id="showcase-related"' in TEMPLATE.read_text(encoding="utf-8")


def test_the_roadmap_tab_renders_the_plan_rows():
    source = RENDERER.read_text(encoding="utf-8")
    assert "lookup(data, 'roadmap')" in source and "renderRoadmap(data);" in source
    template = TEMPLATE.read_text(encoding="utf-8")
    assert 'id="roadmap-table"' in template
    rows = json.loads(FIXTURE.read_text(encoding="utf-8"))["roadmap"]
    assert len(rows) >= 2, "the fixture must carry a planned and an undecided release"


def test_performance_baseline_and_references_rendered_cleanly(browser, base_url):
    """D3 & D6: baseline chart height >= 500px with provenance; references/validations have no raw markdown."""
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    try:
        page.goto(f"{base_url}/#performance", wait_until="networkidle")
        page.wait_for_selector("#baseline-meta")
        meta = page.locator("#baseline-meta").inner_text().strip()
        assert meta, "baseline provenance text is empty"
        box = page.locator("#chart-baseline").bounding_box()
        assert box is not None and box["height"] >= 500, box

        page.goto(f"{base_url}/#validation", wait_until="networkidle")
        refs_text = page.locator("#references").inner_text()
        val_text = page.locator("#validation-table").inner_text()
        for label, txt in (("references", refs_text), ("validation-table", val_text)):
            assert "](" not in txt, f"{label} leaked raw markdown link: {txt[:200]}"
            assert "**" not in txt, f"{label} leaked raw bold markers: {txt[:200]}"
    finally:
        context.close()


def test_hash_routes_focus_and_responsive_layout(browser, base_url):
    """D9: #roadmap and #openscope-glo route cleanly, Tab focus is visible, no overflow/overlap."""
    problems = []
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    _collect(page, problems)
    try:
        for route, selector in (("roadmap", "#roadmap-table"), ("openscope-glo", "#openscope-glo")):
            page.goto(f"{base_url}/index.html#{route}", wait_until="networkidle")
            page.locator(selector).wait_for(state="visible", timeout=10000)

        page.goto(f"{base_url}/index.html#overview", wait_until="networkidle")
        page.locator("#overview h2").wait_for(state="visible", timeout=10000)
        page.keyboard.press("Tab")
        outline = page.evaluate(
            "() => { const el = document.activeElement; "
            "return el ? getComputedStyle(el).outlineStyle : 'none'; }"
        )
        assert outline != "none", f"expected visible focus outline, got {outline!r}"

        for width, height in ((375, 812), (1280, 900)):
            page.set_viewport_size({"width": width, "height": height})
            metrics = page.evaluate(
                """() => {
                  const overflow = document.documentElement.scrollWidth > window.innerWidth;
                  const boxes = Array.from(document.querySelectorAll('#overview .cards .card'))
                    .map((c) => c.getBoundingClientRect());
                  let overlap = false;
                  for (let i = 0; i < boxes.length; i++) {
                    for (let j = i + 1; j < boxes.length; j++) {
                      const a = boxes[i], b = boxes[j];
                      if (a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top) {
                        overlap = true;
                      }
                    }
                  }
                  return { overflow, overlap, scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth };
                }"""
            )
            assert not metrics["overflow"], f"horizontal overflow at {width}x{height}: {metrics}"
            assert not metrics["overlap"], f"card overlap at {width}x{height}: {metrics}"
    finally:
        context.close()
    assert not problems, "\n".join(problems)


def test_the_release_counts_table_breaks_no_word_on_a_narrow_screen(browser, base_url):
    """With all seven kinds the columns do not fit 390 px: the table scrolls, the words stay whole."""
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for release in data["releases"]:
        release["counts_by_kind"] = dict.fromkeys(release["counts_by_kind"], 11)
    context = browser.new_context(viewport={"width": 390, "height": 900})
    try:
        page = context.new_page()
        page.route("**/data.json", lambda route: route.fulfill(json=data))
        page.goto(f"{base_url}/index.html#overview", wait_until="networkidle")
        page.locator("#release-counts-table").wait_for(state="attached", timeout=10000)
        page.locator("summary", has_text="Table of these counts").click()
        lines = page.eval_on_selector_all(
            "#release-counts-table th, #release-counts-table td",
            """cells => cells.map((cell) => {
                 const range = document.createRange();
                 range.selectNodeContents(cell);
                 return [cell.textContent, range.getClientRects().length];
               })""")
        assert len(lines) == 8 * (len(data["releases"]) + 1), lines
        broken = [text for text, count in lines if count != 1]
        assert not broken, f"cells wrapped inside a word: {broken}"
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    finally:
        context.close()
