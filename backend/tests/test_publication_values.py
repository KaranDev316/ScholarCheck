"""Value rules for wording met on real scholarship pages."""

from app.publication.values import value_in_text

TAIWAN = ('The scholarship covers the full cost of tuition and mandatory fees as well as an annual stipend. '
          'It is valued at no less than $40,000 per year CAD.')


def test_a_minimum_is_not_a_denial_of_cover():
    assert value_in_text('coverage', 'full tuition', TAIWAN)
    assert value_in_text('coverage', 'living costs', TAIWAN)


def test_a_real_denial_still_blocks_cover():
    assert not value_in_text('coverage', 'living costs', 'There is no stipend with this award.')
    assert not value_in_text('coverage', 'full tuition', 'It is worth no less than $5,000 but does not cover the full cost of tuition.')


def test_a_fee_reduction_is_a_tuition_reduction():
    assert value_in_text('funding_relationship', 'tuition_reduction', '(Fee reduction) AUD $5,000 per year')
