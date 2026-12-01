import sys, pyarrow.parquet as pq, collections, json, io, wave, os
src, outdir = sys.argv[1], sys.argv[2]
t = pq.read_table(src).to_pylist()
os.makedirs(outdir, exist_ok=True)
meta = []
for r in t:
    aid = r['audio_id']
    vid, s, e = aid.rsplit('_', 2)
    assert s.isdigit() and e.isdigit() and len(vid) == 11, aid
    p = os.path.join(outdir, aid + '.wav')
    with open(p, 'wb') as f: f.write(r['audio']['bytes'])
    with wave.open(p) as w:
        dur = w.getnframes() / w.getframerate(); sr = w.getframerate(); ch = w.getnchannels()
    meta.append(dict(audio_id=aid, video=vid, start=int(s), end=int(e), dur=dur, sr=sr, ch=ch, ref=r['sentence']))
json.dump(meta, open(os.path.join(os.path.dirname(outdir.rstrip('/')), 'out', 'meta.json'), 'w'), ensure_ascii=False, indent=0)
c = collections.Counter(m['video'] for m in meta)
print(len(meta), 'utts', len(c), 'videos', 'total h', sum(m['dur'] for m in meta)/3600, 'sr', set(m['sr'] for m in meta), 'ch', set(m['ch'] for m in meta))
print(sorted(c.values()))
print('dur min/max', min(m['dur'] for m in meta), max(m['dur'] for m in meta))
