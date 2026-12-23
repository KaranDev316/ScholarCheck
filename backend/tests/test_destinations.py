"""Awards studied in several countries: registered, checked against the page, shown and filtered."""
from datetime import UTC, datetime

import pytest

from app.domain.enums import DegreeLevel
from app.domain.models import VARIES, Programme
from app.ingest.queue import claim, register
from app.models.public import public_record
from app.publication.checklist import _statement
from app.publication.facts import MaterialFacts, programme_value
from app.publication.gates import _destination_problems
from tests.publication_helpers import sample_record
from tests.test_model_pass import IDENTITY, SNAPSHOT, adapter, draft
from tests.test_operations import AWARD, Candidate, conn  # noqa: F401


def award(*destinations, study=VARIES):
    programme = Programme(id='masters', name="Master's study", degree_level=DegreeLevel.TAUGHT_MASTER, country=study)
    return sample_record().model_copy(update={'destinations': destinations, 'programmes': (programme,)})


def pages(text):
    return {'snap': SNAPSHOT.model_copy(update={'body': text})}


@pytest.mark.parametrize('record, text, problem', [
    (award('CA', study='CA'), 'Anything.', None),
    (award(VARIES), 'Study in at least two countries.', None),
    (award('JP', 'KE'), 'Universities in Japan and Kenya.', None),
    (award('JP', 'KE'), 'Universities in Japan.', 'does not name Kenya'),
    (award('NE', 'JP'), 'Universities in Japan and Nigeria.', 'does not name NE'),
    (award(VARIES, study='JP'), 'Study in Japan.', 'gives Japan as the country of study'),
    (award(VARIES, 'JP'), 'Study in Japan.', 'not both')])
def test_the_page_must_support_several_destinations(record, text, problem):
    problems = _destination_problems(record, pages(text))
    assert (not problems) if problem is None else any(problem in p for p in problems)


@pytest.mark.parametrize('destinations, label, names', [
    (('CA',), 'Canada', ('Canada',)),
    (('CA', 'DE'), 'Canada, Germany', ('Canada', 'Germany')),
    (('CA', 'DE', 'JP', 'FR'), 'Multiple countries', ('Canada', 'Germany', 'Japan', 'France')),
    ((VARIES,), 'Multiple countries', ('Multiple countries',))])
def test_students_see_the_countries_and_never_an_invented_one(destinations, label, names):
    from types import SimpleNamespace
    shown = public_record(award(*destinations), SimpleNamespace(facts=MaterialFacts(facts=())), datetime(2026, 12, 1, tzinfo=UTC))
    assert (shown.country, shown.countries) == (label, names)


def several(**changes):
    return Candidate(**{**AWARD.__dict__, 'country': VARIES, 'destinations': ('CA', 'DE'), **changes})


def test_a_fixed_list_survives_the_queue(conn):  # noqa: F811
    register(conn, several())
    taken = claim(conn, AWARD.id)
    assert taken == several() and taken.identity['destinations'] == ['CA', 'DE']
    assert several(destinations=()).identity['destinations'] == [VARIES]
    assert AWARD.identity['destinations'] == ['CA']


@pytest.mark.parametrize('changes', [{'country': 'CA'}, {'destinations': ('CA',)}, {'destinations': ('CA', 'QQ')}])
def test_a_wrong_list_is_not_registered(conn, changes):  # noqa: F811
    with pytest.raises(ValueError, match='two or more known countries'):
        register(conn, several(**changes))


def test_only_these_awards_change_what_the_models_are_asked():
    def note(destinations):
        seen = []
        adapter(draft(), seen)({'task': 'extract', 'identity': {**IDENTITY, 'destinations': destinations},
                                'snapshots': [SNAPSHOT.model_dump(mode='json')], 'previous_record': None})
        return 'destination_note' in str(seen)
    assert (note(['CA']), note([VARIES]), note(['CA', 'DE'])) == (False, True, True)
    def asked(country):
        value = programme_value(award(VARIES, study=country).programmes[0])
        return _statement({'subject': 'programme:masters', 'kind': 'programme', 'value': value}, {})
    assert 'more than one country' in asked(VARIES) and 'more than one country' not in asked('CA')
