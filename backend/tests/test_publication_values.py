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


def _round(name, date, stage='scholarship'):
    from app.models.public import PublicRound
    from app.publication.meaning import is_later_step as _is_later_step
    return PublicRound(id=name.lower().replace(' ', '-'), round=name, date_as_published=date,
                       status='Deadline published', note=f'Apply online; {stage}',
                       later_step=_is_later_step(name, stage))


def _deadline(*rounds):
    from types import SimpleNamespace
    from app.models.public import _derive_deadline
    return _derive_deadline(SimpleNamespace(summary='An award.', rounds=(), links=SimpleNamespace(requirements_url='https://example.org/')), list(rounds))


def test_a_nomination_date_never_reads_as_the_students_deadline():
    shown = _deadline(_round('Application', '1 December 2020'), _round('Programme step', '20 January 2099', 'nomination'))
    assert (shown.type, shown.date) == ('fixed', '2020-12-01')


def test_a_later_steps_date_is_not_the_main_deadline():
    assert _deadline(_round('Second stage, March award', '15 January')).type == 'unknown'
    assert _deadline(_round('Round 1', '2 November 2020'), _round('Round 1 final transcripts', '15 December 2020')).date == '2020-11-02'


def test_every_undated_deadline_is_quoted():
    note = _deadline(_round('International', '31 August'), _round('Domestic', '31 October')).note
    assert '“31 August”; “31 October”' in note
