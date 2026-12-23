"""What students see: a label of ours only for confirmed cover, the provider's words for the rest."""
from app.models.public import essentials, public_record
from app.publication.contracts import OmissionCheck
from app.publication.second_reading import second_findings
from app.publication.settle import _answered
from tests.test_autonomy import judge, reading
from tests.test_model_pass import draft, stated
from tests.test_operations import BODY
from tests.test_semantics import funding


def shown(line, text, kind, **more):
    record, report, _, _ = judge(BODY + '\n' + line, funding=[{**funding(7, text, kind=kind), 'id': 'part', **more}])
    return public_record(record, report, report.checked_at)


def test_a_kind_that_is_not_confirmed_gets_no_label():  # auckland-te-herenga, edinburgh-informatics
    before = shown('Up to $33,000 pa for living support', 'Up to $33,000 pa for living support.', 'living_support')
    after = essentials(before)
    assert before.coverage.living_costs.state == 'partial'
    assert after.coverage.living_costs.state == 'unspecified' and after.coverage.living_costs.detail is None
    assert after.components[0].label == 'Award component' and after.components[0].note == before.components[0].note
    assert after.funding_type is None


def test_confirmed_cover_keeps_its_label():
    after = essentials(shown('The award pays full tuition.', 'Full tuition.', 'tuition', coverage=stated('full tuition', 7)))
    assert after.coverage.tuition.state == 'stated' and after.components[0].label == 'Tuition' and after.funding_type == 'Tuition'


def test_a_round_that_ended_is_not_called_open():  # edinburgh-surgery-online
    entry = {**draft()['rounds'][0], 'label': stated('2026 scholarship applications, now open', 7), 'deadline': stated('29 May 2026', 7)}
    record, report, _, _ = judge(BODY + '\nApplications are now open. The deadline is 29 May 2026.', rounds=[entry])
    assert essentials(public_record(record, report, report.checked_at)).rounds[0].round == '2026 scholarship applications'


def test_a_label_nobody_sees_holds_no_record():  # auckland-edmund-crampin, edinburgh-alistair-henderson
    record, report, pages, _ = judge(BODY + '\nplus compulsory fees', funding=[*draft()['funding'], {**funding(7, 'Compulsory fees.'), 'id': 'fees'}])
    assert second_findings(record, report, pages, reading(tuition={'value': 'full', 'lines': [7]})) == []


def test_a_benefit_that_is_missing_still_does():
    record, report, pages, _ = judge(BODY + '\nReturn airfare is paid.')
    assert [f.code for f in second_findings(record, report, pages, reading(flights={'value': 'full', 'lines': [7]}))] == ['second_cover']


def test_a_cover_dispute_ends_after_one_repair():  # uq-aboriginal-research, uq-the-queensland-commitment
    record = judge(BODY + '\na living stipend', funding=[{**funding(7, 'A living stipend.', kind='living_support'), 'id': 'living'}])[0]
    entry = OmissionCheck(fact='component:living.coverage', stated=True, detail='A stipend in its own right.', snapshot_id='snap-page', excerpt='a living stipend')
    assert not _answered(entry, record) and _answered(entry, record, last=True)
