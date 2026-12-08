"""SPEC §§3–5, 9, 11–12 geometry, loading and LOS acceptance."""
from itertools import combinations, product
import pytest
from ambushkit import hexgrid, los, movement, content
from red_support import fixture_yaml, variant, play
from los_oracle import visible as oracle_visible, distance as oracle_distance, traces as oracle_traces

LABELS = [f'{c}{r}' for c in 'ABCDEF' for r in range(1, 7)]
LOS = fixture_yaml('los.yaml')


@pytest.mark.goal('G1')
@pytest.mark.parametrize('label', LABELS)
def test_label_round_trip(label):
    assert hexgrid.to_label(hexgrid.from_label(label)) == label


@pytest.mark.goal('G1')
@pytest.mark.parametrize('a,d,b', [(a,d,b) for a, neighbors in {
    'A3': ['A2','B2','B3','A4'], 'E2': ['E1','F1','F2','E3','D2','D1'],
    'E3': ['E2','F2','F3','E4','D3','D2'], 'D3': ['D2','E3','E4','D4','C4','C3']
}.items() for d,b in enumerate(neighbors,1)])
def test_normative_directions(a,d,b):
    assert hexgrid.neighbor(hexgrid.from_label(a), d) == hexgrid.from_label(b)


@pytest.mark.goal('G1')
def test_metric_and_neighbor_symmetry():
    coords = [hexgrid.from_label(label) for label in LABELS]
    for a,b in product(coords, repeat=2):
        assert hexgrid.distance(a,b) >= 0
        assert (hexgrid.distance(a,b) == 0) == (a == b)
        assert hexgrid.distance(a,b) == hexgrid.distance(b,a)
        for c in coords:
            assert hexgrid.distance(a,c) <= hexgrid.distance(a,b)+hexgrid.distance(b,c)
    for a,d in product(coords, range(1,7)):
        b = hexgrid.neighbor(a,d)
        assert hexgrid.distance(a,b) == 1
        assert hexgrid.neighbor(b,(d+2)%6+1) == a


@pytest.mark.goal('G1')
def test_canonical_hexside():
    a,b = map(hexgrid.from_label, ('E2','D2'))
    assert hexgrid.hexside_key(a,b) == hexgrid.hexside_key(b,a) == 'D2|E2'


@pytest.mark.goal('G1')
def test_pack_loads_and_map_prints(pack_root):
    assert content.load_pack(pack_root / 'ridge_farm') is not None
    game = play(pack_root, 'load ridge_farm')
    text = game.query('map')
    assert all(character in text for character in ('A', 'F', '1', '6'))
    assert len(text.splitlines()) >= 6


@pytest.mark.goal('G1')
@pytest.mark.parametrize('filename,edit', [
    ('map.yaml', lambda d: d['hexsides'].update({'A1|F6':'crest'})),
    ('mission.yaml', lambda d: d['conditions'][1]['hexes']['D3'].update(entry={'para':9999})),
    ('mission.yaml', lambda d: d['conditions'][1]['hexes']['D3'].update(move='Z9')),
    ('paragraphs.yaml', lambda d: d['mission'][104]['effects'][0]['activate'].update(enemy=999)),
    ('paragraphs.yaml', lambda d: d['mission'][101].update(effects=[{'unknown_verb':True}])),
    ('paragraphs.yaml', lambda d: d['enemy_move'].update({101:{'text':'duplicate','effects':[]}})),
], ids=['nonadjacent','missing-para','bad-hex','bad-enemy','unknown-verb','duplicate-para'])
def test_invalid_references_rejected_at_load(tmp_path,pack_root,filename,edit):
    root = variant(tmp_path,pack_root,filename,edit)
    with pytest.raises(ValueError):
        content.load_pack(root / 'ridge_farm')


@pytest.mark.goal('G2')
@pytest.mark.parametrize('a,b,expected', [('A3','B3',1),('B3','B4',2),('D2','E2',2),
    ('E2','D2',2),('D3','E3',1),('E2','E3',1),('E4','F4',3),('A5','A6',3)])
def test_standing_cost(pack,a,b,expected):
    assert movement.standing_cost(pack,a,b) == expected


@pytest.mark.goal('G3')
@pytest.mark.parametrize('case',LOS['cases'],ids=[f"{c['from']}-{c['to']}" for c in LOS['cases']])
def test_los_fixture_both_directions(pack,case):
    a,b = case['from'],case['to']
    expected = case['expect'] == 'clear'
    assert los.visible(pack,a,b) == expected
    assert los.visible(pack,b,a) == expected


@pytest.mark.goal('G3')
@pytest.mark.parametrize('origin,expected',LOS['fans'].items())
def test_visibility_fan(pack,origin,expected):
    assert {h for h in LABELS if h != origin and los.visible(pack,origin,h)} == set(expected)


@pytest.mark.goal('G3')
@pytest.mark.parametrize('a,b',list(combinations(LABELS,2)))
def test_oracle_and_neighbor_chains(pack,raw_pack,a,b):
    expected = oracle_visible(a,b,raw_pack['map'],raw_pack['tables'])
    assert los.visible(pack,a,b) == los.visible(pack,b,a) == expected
    assert oracle_visible(b,a,raw_pack['map'],raw_pack['tables']) == expected
    for start,end in ((a,b),(b,a)):
        assert los.traces(pack,start,end) == oracle_traces(start,end)
        for chain in los.traces(pack,start,end):
            assert chain[0] == start and chain[-1] == end
            assert all(oracle_distance(p,q) == 1 for p,q in zip(chain,chain[1:]))


def test_oracle_matches_original_fixtures(raw_pack):
    board,tables = raw_pack['map'],raw_pack['tables']
    for case in LOS['cases']:
        a,b = case['from'],case['to']
        assert oracle_visible(a,b,board,tables) == oracle_visible(b,a,board,tables) == (case['expect']=='clear')
    for a,expected in LOS['fans'].items():
        assert {b for b in LABELS if a!=b and oracle_visible(a,b,board,tables)} == set(expected)
