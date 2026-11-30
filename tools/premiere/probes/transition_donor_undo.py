import json, shutil, sys
from pathlib import Path
sys.path.insert(0, 'tools/premiere')
sys.path.insert(0, '.claude/skills/verify-cutdeck/scripts')
import snapshot
from cdv import premiere
from cutdeck.prproj_reader import read_project

LONG = chr(92) * 2 + '?' + chr(92)
OUT = Path('output/coverage/transition-donor')


def state(tag):
    snapshot.guard_fixture(premiere('list_project', {})['path'])
    p = premiere('save_project', {})['path']
    snapshot.guard_fixture(p)
    dst = OUT / f'{tag}.prproj'
    shutil.copyfile(p.removeprefix(LONG), dst)
    seqs = {s['name']: s['video_tracks'][0].get('transitions') for s in read_project(dst)['sequences']}
    return dst, seqs


for n in (1, 2):
    premiere('menu_command', {'path': 'Edit > Undo', 'focus': None})
    path, seqs = state(f'undo-{n}')
    print(n, json.dumps({k: (v and [(t['start'], t['end']) for t in v]) for k, v in seqs.items()}, ensure_ascii=False))
print('baseline diff vs master:', snapshot.effect(Path('output/verify-cutdeck/fixture/master.prproj'), path))
