"""Draft pages (`draft: true`) and provider facts (config/providers.yml + provider_fact shortcode)."""

import logging
from datetime import date
from pathlib import Path

import pytest
import yaml

from snapinsight import __main__ as cli
from snapinsight.config import SiteSettings
from snapinsight.content import ContentError, load_content
from snapinsight.content.checker import Checker, Settings
from snapinsight.content.providers import confirmed_fact, load_providers
from snapinsight.content.shortcodes import NOT_CONFIRMED_HTML, ShortcodeRenderer
from snapinsight.deals.feed import FeedConfig
from snapinsight.site.build import SiteBuilder, _env

ROOT = Path(__file__).resolve().parents[1]
CFG = FeedConfig.load(ROOT / "config" / "deals.yml")
SETTINGS = SiteSettings("snapinsight.co.uk", "https://snapinsight.co.uk", "hello@snapinsight.co.uk")
TODAY = date(2026, 12, 9)


def page(title, slug, body="Plain words.", draft=None, ptype="guide", published="2026-12-09"):
    extra = "" if draft is None else f"draft: {str(draft).lower()}\n"
    return (f"---\ntitle: {title}\nslug: {slug}\ndescription: A test page.\ntype: {ptype}\n"
            f"published: {published}\nupdated: {published}\nauthor: SnapInsight team\n{extra}---\n{body}\n")


def make_content(tmp_path):
    root = tmp_path / "content"
    (root / "guides").mkdir(parents=True)
    (root / "posts").mkdir()
    (root / "guides" / "live.md").write_text(page("Live guide", "live"))
    (root / "guides" / "wip.md").write_text(page("Work in progress", "wip", draft=True))
    (root / "posts" / "wip-news.md").write_text(page("Draft post", "wip-news", draft=True, ptype="roundup"))
    return root


# ---- drafts -----------------------------------------------------------------------------------
def test_drafts_are_left_out_unless_asked_for(tmp_path):
    root = make_content(tmp_path)
    live = load_content(root)
    assert [g.slug for g in live.guides] == ["live"] and live.posts == []
    preview = load_content(root, include_drafts=True)
    assert [g.slug for g in preview.guides] == ["live", "wip"] and all(
        p.draft for p in preview.posts) and len(preview.posts) == 1
    assert next(g for g in preview.guides if g.slug == "live").draft is False


def test_draft_must_be_true_or_false(tmp_path):
    root = make_content(tmp_path)
    (root / "guides" / "bad.md").write_text(page("Bad", "bad").replace("---\nPlain", "draft: maybe\n---\nPlain"))
    with pytest.raises(ContentError, match="'draft' must be true or false"):
        load_content(root)


def test_draft_slug_still_cannot_clash_with_a_live_page(tmp_path):
    root = make_content(tmp_path)
    (root / "guides" / "clash.md").write_text(page("Another", "wip"))
    with pytest.raises(ContentError, match="already used"):
        load_content(root)


def build(tmp_path, root, include_drafts):
    content = load_content(root, include_drafts=include_drafts)
    return SiteBuilder(tmp_path / "site", SETTINGS).build(deals=None, feed_cfg=CFG, content=content)


def test_live_build_has_no_draft_page_listing_sitemap_or_feed(tmp_path):
    site = build(tmp_path, make_content(tmp_path), include_drafts=False)
    assert (site / "guides" / "live" / "index.html").exists()
    assert not (site / "guides" / "wip").exists() and not (site / "news" / "wip-news").exists()
    assert "Work in progress" not in (site / "guides" / "index.html").read_text()
    sitemap = (site / "sitemap.xml").read_text()
    assert "/guides/live/" in sitemap and "wip" not in sitemap
    assert not (site / "feed.xml").exists() and not (site / "news").exists()  # only drafts in posts


def test_preview_build_renders_drafts_but_keeps_them_out_of_sitemap_and_feed(tmp_path):
    site = build(tmp_path, make_content(tmp_path), include_drafts=True)
    html = (site / "guides" / "wip" / "index.html").read_text()
    assert "Draft preview." in html and "<h1>Work in progress</h1>" in html
    assert "Draft preview." not in (site / "guides" / "live" / "index.html").read_text()
    assert "(draft)" in (site / "guides" / "index.html").read_text()
    sitemap = (site / "sitemap.xml").read_text()
    assert "wip" not in sitemap and "/guides/live/" in sitemap
    assert not (site / "feed.xml").exists()


def test_draft_with_a_live_post_keeps_feed_free_of_drafts(tmp_path):
    root = make_content(tmp_path)
    (root / "posts" / "ok.md").write_text(page("Real round-up", "real", ptype="news").replace(
        "---\nPlain", "source_url: https://www.ofcom.org.uk/x\n---\nPlain"))
    site = build(tmp_path, root, include_drafts=True)
    feed = (site / "feed.xml").read_text()
    assert "Real round-up" in feed and "Draft post" not in feed


def test_cli_flag_controls_drafts_in_sample_build(tmp_path, monkeypatch):
    root = make_content(tmp_path)
    monkeypatch.setattr(cli, "CONTENT_DIR", root)
    normal, preview = tmp_path / "normal", tmp_path / "preview"
    assert cli.main(["build-site", "--sample", "--out", str(normal), "--data-dir", str(tmp_path)]) == 0
    assert not (normal / "guides" / "wip").exists() and not (normal / "guides" / "live").exists()
    assert cli.main(["build-site", "--sample", "--include-drafts", "--out", str(preview),
                     "--data-dir", str(tmp_path)]) == 0
    assert (preview / "guides" / "wip" / "index.html").exists()
    assert (preview / "guides" / "choosing-a-sim-only-deal" / "index.html").exists()  # sample content kept
    assert "wip" not in (preview / "sitemap.xml").read_text()


def checker(tmp_path, root):
    return Checker(data_dir=tmp_path, today=TODAY, settings=Settings.load(), content_roots=[root])


def test_checker_still_checks_drafts(tmp_path):
    root = make_content(tmp_path)
    (root / "guides" / "wip.md").write_text(page("Work in progress", "wip", draft=True,
                                                 body="This is always the best."))
    fails = checker(tmp_path, root).check_paths([root / "guides"])
    assert any(f.rule == "claims" and "wip.md" in f.path for f in fails)
    (root / "guides" / "wip.md").write_text(page("Work in progress", "wip", draft=True))
    assert checker(tmp_path, root).check_paths([root / "guides"]) == []


def test_checker_flags_bad_provider_fact_shortcode(tmp_path):
    root = make_content(tmp_path)
    ok = '{{ provider_fact(provider="Lebara Mobile", field="network") }}'
    (root / "guides" / "wip.md").write_text(page("Work in progress", "wip", draft=True, body=ok))
    assert checker(tmp_path, root).check_paths([root / "guides"]) == []
    bad = '{{ provider_fact(provider="Lebara Mobile", field="colour") }}'
    (root / "guides" / "wip.md").write_text(page("Work in progress", "wip", draft=True, body=bad))
    fails = checker(tmp_path, root).check_paths([root / "guides"])
    assert [f.rule for f in fails] == ["shortcode"] and "field must be one of" in fails[0].reason


# ---- provider facts ------------------------------------------------------------------------------
def write_providers(tmp_path, facts, name="Test Mobile"):
    path = tmp_path / "providers.yml"
    path.write_text(yaml.safe_dump({"providers": [{"name": name, "facts": facts}]}))
    return path


GOOD = {"value": "Uses the Example network", "source_url": "https://example.com/network",
        "checked_on": "2026-12-01"}


def renderer(providers):
    return ShortcodeRenderer(_env(), None, None, providers, TODAY)


def render(r, field="network", provider="Test Mobile"):
    text, blocks = r.expand(f'{{{{ provider_fact(provider="{provider}", field="{field}") }}}}', "x.md")
    return blocks[next(iter(blocks))]


def test_shipped_providers_file_is_empty_of_values():
    raw = yaml.safe_load((ROOT / "config" / "providers.yml").read_text())
    assert raw["providers"] == []
    assert load_providers(ROOT / "config" / "providers.yml") == {}


def test_confirmed_fact_shows_value_and_source_link(tmp_path):
    r = renderer(load_providers(write_providers(tmp_path, {"network": GOOD})))
    html = render(r, provider="test mobile")  # name match ignores capitals
    assert "Uses the Example network" in html
    assert 'href="https://example.com/network"' in html and "Source, checked 1 December 2026" in html


def test_missing_provider_or_field_says_not_confirmed(tmp_path):
    r = renderer(load_providers(write_providers(tmp_path, {"network": GOOD})))
    assert render(r, field="eu_roaming") == NOT_CONFIRMED_HTML
    assert render(r, provider="Nobody Mobile") == NOT_CONFIRMED_HTML
    assert renderer({}).provider_fact(provider="X", field="network") == NOT_CONFIRMED_HTML
    assert 'href="/how-we-check-prices/"' in NOT_CONFIRMED_HTML and "Not confirmed yet" in NOT_CONFIRMED_HTML


def test_empty_placeholder_values_count_as_missing(tmp_path):
    empty = {"value": None, "source_url": None, "checked_on": None}
    r = renderer(load_providers(write_providers(tmp_path, {"network": empty})))
    assert render(r) == NOT_CONFIRMED_HTML


def test_stale_fact_is_not_confirmed_and_logged(tmp_path, caplog):
    stale = {**GOOD, "checked_on": "2026-08-01"}  # 130 days before TODAY
    providers = load_providers(write_providers(tmp_path, {"network": stale}))
    with caplog.at_level(logging.WARNING, logger="snapinsight"):
        assert render(renderer(providers)) == NOT_CONFIRMED_HTML
    assert "treated as not confirmed" in caplog.text
    edge = {**GOOD, "checked_on": "2026-08-11"}  # exactly 120 days: still fine
    assert confirmed_fact(load_providers(write_providers(tmp_path, {"network": edge})),
                          "Test Mobile", "network", TODAY) is not None


def test_incomplete_fact_is_ignored_not_an_error(tmp_path):
    for broken in ({**GOOD, "source_url": ""}, {**GOOD, "source_url": "javascript:alert(1)"},
                   {**GOOD, "checked_on": "last week"}):
        r = renderer(load_providers(write_providers(tmp_path, {"network": broken})))
        assert render(r) == NOT_CONFIRMED_HTML


def test_values_are_escaped_and_yes_no_read_plainly(tmp_path):
    facts = {"network": {**GOOD, "value": "<b>Hi</b> & co"}, "esim_supported": {**GOOD, "value": True}}
    r = renderer(load_providers(write_providers(tmp_path, facts)))
    assert "&lt;b&gt;Hi&lt;/b&gt; &amp; co" in render(r) and "<b>" not in render(r)
    assert ">Yes " in render(r, field="esim_supported")


def test_unknown_fact_name_in_shortcode_is_an_author_error():
    with pytest.raises(ContentError, match="field must be one of"):
        renderer({}).expand('{{ provider_fact(provider="X", field="colour") }}', "x.md")
    with pytest.raises(ContentError, match="needs provider"):
        renderer({}).expand('{{ provider_fact(field="network") }}', "x.md")


def test_provider_fact_renders_inline_in_a_built_guide(tmp_path):
    root = make_content(tmp_path)
    body = 'Network: {{ provider_fact(provider="Test Mobile", field="network") }}. Roaming: ' \
           '{{ provider_fact(provider="Test Mobile", field="eu_roaming") }}.'
    (root / "guides" / "live.md").write_text(page("Live guide", "live", body=body))
    providers = load_providers(write_providers(tmp_path, {"network": GOOD}))
    content = load_content(root)
    site = SiteBuilder(tmp_path / "site", SETTINGS, providers=providers).build(
        deals=None, feed_cfg=CFG, content=content)
    html = (site / "guides" / "live" / "index.html").read_text()
    assert "SNAPSHORTCODE" not in html and "Uses the Example network" in html
    assert "Roaming: <span class=\"provider-fact not-confirmed\">" in html


# ---- the shipped Phase 8 drafts and owner's notes -----------------------------------------------
def test_shipped_guides_are_all_drafts_so_the_live_build_has_none():
    shipped = sorted((ROOT / "content" / "guides").glob("*.md"))
    shipped = [p for p in shipped if p.name.lower() != "readme.md"]
    assert len(shipped) == 15
    assert load_content(ROOT / "content").guides == []
    preview = load_content(ROOT / "content", include_drafts=True)
    assert len(preview.guides) == 15 and all(g.draft and g.author == "SnapInsight team" for g in preview.guides)


def test_shipped_drafts_pass_the_checker():
    fails = Checker(data_dir=ROOT / "data", today=TODAY, settings=Settings.load()).check_paths(
        [ROOT / "content" / "guides"])
    assert fails == []


def test_owner_notes_in_html_comments_never_reach_the_page_or_the_checker(tmp_path):
    root = make_content(tmp_path)
    body = "Visible words.\n\n<!-- OWNER NOTE: it is always the best, see https://evil.example.com/x -->\n\nMore."
    (root / "guides" / "live.md").write_text(page("Live guide", "live", body=body))
    html = (build(tmp_path, root, include_drafts=False) / "guides" / "live" / "index.html").read_text()
    assert "Visible words." in html and "OWNER NOTE" not in html and "evil.example.com" not in html
    assert checker(tmp_path, root).check_paths([root / "guides"]) == []
