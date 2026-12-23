"""html-text/2: table rows stay whole and template residue is removed; v1 is unchanged."""
import pytest

from app.collect.extract import PARSER_V1, PARSER_V2, PARSER_V3, PARSER_V4, extract_text

FILLER = "<p>" + "Official scholarship page text. " * 20 + "</p>"

PAGE = f"""<html><body><main>
<h1>Research stipend</h1>
<div data-slot="appliedCssClassNames">m-hero--simple</div>
<p data-slot="srcset">1280.1280.jpeg 1280w</p>
<div data-slot="linkTarget">_self</div>
<div data-slot="description">Scholarships for research students</div>
<span aria-hidden="true">/content/dam/icons/globe.svg</span>
<nav-menu hidden><a>Courses</a><a>Alumni</a></nav-menu>
<p>ispopup: false Submit the form ispopup:</p>
<p>Title :  Higher degree</p>
<p>Description : You must be enrolled in a higher degree.</p>
<p>Link URL:  </p>
<p>Icon: /content/dam/icons/approved-icons/globe-hat.svg </p>
<table>
<tr><th>Period</th><th>Submission deadline</th><th>&nbsp;</th></tr>
<tr><td>Research Period 1, 2028</td><td>10 September 2027</td><td>&nbsp;</td></tr>
<tr><td>Stipend</td><td><p>$44,293 p.a.</p><p>(2027 rate)</p></td></tr>
</table>
{FILLER}
</main></body></html>"""


def test_table_rows_render_as_single_lines():
    text = extract_text(PAGE, PARSER_V2)
    assert "Period | Submission deadline" in text.splitlines()
    assert "Research Period 1, 2028 | 10 September 2027" in text.splitlines()
    assert "Stipend | $44,293 p.a. (2027 rate)" in text.splitlines()


def test_configuration_hidden_and_template_residue_are_dropped():
    text = extract_text(PAGE, PARSER_V2)
    for residue in ("m-hero--simple", "1280w", "_self", "globe.svg", "Courses", "ispopup",
                    "Link URL", "Icon:", "Title :", "Description :"):
        assert residue not in text, residue
    lines = text.splitlines()
    assert "Scholarships for research students" in lines
    assert "Submit the form" in lines
    assert "Higher degree" in lines
    assert "You must be enrolled in a higher degree." in lines


def test_v1_rendering_is_unchanged():
    text = extract_text(PAGE, PARSER_V1)
    assert "m-hero--simple" in text
    assert "ispopup: false Submit the form ispopup:" in text
    assert "Research Period 1, 2028\n10 September 2027" in text


@pytest.mark.parametrize("version", [PARSER_V1, PARSER_V2, PARSER_V3])
def test_a_rendering_is_stable_when_rendered_again(version):
    text = extract_text(PAGE, version)
    assert extract_text(text, version) == text


def test_v3_keeps_collapsed_panels_and_still_drops_hidden_decoration():
    page = PAGE.replace("<table>", """<h2>Eligibility</h2>
<div class="accordion" hidden><p>You must be enrolled full-time.</p></div>
<section aria-hidden="true"><ul><li>Awards are paid in three instalments.</li></ul></section><table>""", 1)
    old, new = extract_text(page, PARSER_V2), extract_text(page, PARSER_V3)
    for text in ("You must be enrolled full-time.", "Awards are paid in three instalments."):
        assert text not in old and text in new.splitlines()
    for residue in ("m-hero--simple", "1280w", "_self", "globe.svg", "Courses", "ispopup"):
        assert residue not in new, residue


def test_v3_is_the_default_and_unknown_versions_are_refused():
    assert extract_text(PAGE) == extract_text(PAGE, PARSER_V3)
    with pytest.raises(ValueError):
        extract_text(PAGE, "html-text/9")


def test_a_heading_outside_the_main_region_still_names_the_page():
    """UBC award pages: eight unseen awards were passed over because the text never named them."""

    words = "<p>$20,000 for master's students.</p>" * 20
    page = f'<h1 class="page-title"><span>WorkSafe Training &amp; Research Awards</span></h1><main>{words}</main>'
    old, new = extract_text(page, PARSER_V3), extract_text(page, PARSER_V4)
    assert "WorkSafe" not in old and new == "WorkSafe Training & Research Awards\n" + old
    inside = f"<main><h1>WorkSafe Awards</h1>{words}</main>"
    assert extract_text(inside, PARSER_V4) == extract_text(inside, PARSER_V3)
