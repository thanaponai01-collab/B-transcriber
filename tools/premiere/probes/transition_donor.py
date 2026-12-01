"""Route 1 for changing a transition already on the timeline: a patched donor through import_sequences."""
import gzip, json, re, shutil, sys, time
from pathlib import Path

sys.path.insert(0, 'tools/premiere')
sys.path.insert(0, '.claude/skills/verify-cutdeck/scripts')
import snapshot
from cdv import premiere
from cutdeck.prproj_donor import write_donor
from cutdeck.prproj_reader import read_project

LONG = chr(92) * 2 + '?' + chr(92)
TPS = 254016000000
OUT = Path('output/coverage/transition-donor'); OUT.mkdir(parents=True, exist_ok=True)
SEQ, NEW = 'fixture simple', 'fixture simple (transition 0.5 s)'
log = {}


def save(tag):
    snapshot.guard_fixture(premiere('list_project', {})['path'])
    p = premiere('save_project', {})['path']
    snapshot.guard_fixture(p)
    dst = OUT / f'{tag}.prproj'
    shutil.copyfile(p.removeprefix(LONG), dst)
    return dst


def transitions(path, name):
    seq = next(s for s in read_project(path)['sequences'] if s['name'] == name)
    return seq['video_tracks'][0].get('transitions')


# 1. a transition on the fixture, saved
premiere('open_sequence', {'sequence': SEQ})
premiere('add_transition', {'sequence': SEQ, 'clips': ['V1@0'], 'transition': 'AE.ADBE Cross Dissolve New'})
src = save('with-transition')
log['source'] = transitions(src, SEQ)

# 2. donor: renamed, fresh GUID, the transition's start moved to 5.5 s and its cut position to 0.5 s
donor = OUT / 'donor.prproj'
meta = write_donor(src, donor, sequence=SEQ, name=NEW)
xml = gzip.decompress(donor.read_bytes()).decode('utf-8')
blocks = re.findall(r'<VideoTransitionTrackItem [\s\S]*?</VideoTransitionTrackItem>', xml)
assert len(blocks) == 1, len(blocks)
b = blocks[0]
nb = b.replace(f'<Start>{5 * TPS}</Start>', f'<Start>{int(5.5 * TPS)}</Start>', 1)
nb = nb.replace(f'<Alignment>{TPS}</Alignment>', f'<Alignment>{TPS // 2}</Alignment>', 1)
assert nb != b and nb.count('<Start>') == 1
xml = xml.replace(b, nb, 1)
donor.write_bytes(gzip.compress(xml.encode('utf-8')))
log['donor_offline'] = transitions(donor, NEW)

# 3. import, read back from Premiere's own save, render frames
t0 = time.perf_counter()
log['import'] = premiere('import_sequences', {'path': str(donor.resolve()), 'sequence_ids': [meta['sequence_id']]})
log['import_s'] = round(time.perf_counter() - t0, 3)
after = save('after-import')
log['imported_saved'] = transitions(after, NEW)
log['original_saved'] = transitions(after, SEQ)
frames = {}
for name in (SEQ, NEW):
    for t in (5.25, 5.75):
        png = premiere('export_frame', {'sequence': name, 'ticks': str(int(t * TPS))})['path']
        frames[f'{name}@{t}'] = str(shutil.copyfile(png, OUT / f'{"new" if name == NEW else "orig"}-{t}.png'))
log['frame_change_new_vs_orig'] = {t: round(snapshot.frame_change(Path(frames[f'{SEQ}@{t}']), Path(frames[f'{NEW}@{t}'])), 4)
                                   for t in (5.25, 5.75)}
print(json.dumps(log, indent=1, ensure_ascii=False, default=str))
(OUT / 'result.json').write_text(json.dumps(log, indent=1, ensure_ascii=False, default=str), encoding='utf-8')
