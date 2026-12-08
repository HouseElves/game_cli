"""Original, unmodified acceptance scripts and fire fixture cases."""
import pytest
from ambushkit import fire, script
from red_support import red, ROOT, fixture_yaml

FIRE = fixture_yaml('fire.yaml')

@pytest.mark.goal('G10')
def test_playthrough_a(pack_root):
    engine = script.run_script(ROOT / 'tests/fixtures/playthrough_A.txt', pack_root)
    script.assert_expectation(engine, 'at A F3')
    script.assert_expectation(engine, 'not victory')


@pytest.mark.goal('G13')
def test_playthrough_f(pack_root):
    engine = script.run_script(ROOT / 'tests/fixtures/playthrough_F_fire.txt', pack_root)
    script.assert_expectation(engine, 'mode rounds')
    script.assert_expectation(engine, 'enemy Q killed')


@pytest.mark.goal('G13')
@pytest.mark.parametrize('case',FIRE['fire_number'])
def test_fire_number_and_hits(raw_pack,case):
    context = {key: value for key,value in case.items() if key not in ('expect','hits','misses')}
    number = fire.fire_number(raw_pack['tables']['fire'],**context)
    assert number == case['expect']
    for die in case['hits']:
        assert fire.hits(number,die)
    for die in case['misses']:
        assert not fire.hits(number,die)


@pytest.mark.goal('G13')
@pytest.mark.parametrize('case',FIRE['damage'])
def test_damage(raw_pack,case):
    assert fire.damage(raw_pack['tables']['fire'],case['ds'],case['wounds'],case['die']) == case['expect']


@pytest.mark.goal('G10')
def test_script_expected_rejection_and_comments(pack_root,tmp_path):
    path = tmp_path / 'rejection.txt'
    path.write_text('load ridge_farm\nsquad load\nA enter A3 # comment\n'
                    '! A move 6\nexpect at A A3\n',encoding='utf-8')
    engine = script.run_script(path,pack_root)
    script.assert_expectation(engine,'at A A3')


@pytest.mark.goal('G10')
def test_script_fails_bad_expectation_with_line_number(pack_root,tmp_path):
    path = tmp_path / 'bad.txt'
    path.write_text('load ridge_farm\nsquad load\nA enter A3\nexpect at A F6\n',encoding='utf-8')
    with pytest.raises(AssertionError,match=r'(?i)line\s+4'):
        script.run_script(path,pack_root)


@pytest.mark.goal('G10')
def test_script_rejects_unexpected_acceptance(pack_root,tmp_path):
    path = tmp_path / 'bad-rejection.txt'
    path.write_text('load ridge_farm\nsquad load\n! A enter A3\n',encoding='utf-8')
    with pytest.raises(AssertionError):
        script.run_script(path,pack_root)
