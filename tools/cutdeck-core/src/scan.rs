use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

fn frame_thumb(frame: &[u8], width: usize, height: usize, thumb_k: usize) -> Vec<f64> {
    let tw = width / thumb_k;
    let th = height / thumb_k;
    let area = (thumb_k * thumb_k) as f64;
    let mut out = vec![0.0f64; th * tw];
    for ty in 0..th {
        let y0 = ty * thumb_k;
        for tx in 0..tw {
            let x0 = tx * thumb_k;
            let mut sum = 0.0f64;
            for dy in 0..thumb_k {
                let row = ((y0 + dy) * width + x0) * 3;
                for dx in 0..thumb_k {
                    let p = row + dx * 3;
                    let rgb_sum = frame[p] as u16 + frame[p + 1] as u16 + frame[p + 2] as u16;
                    sum += (rgb_sum as f64) / 3.0;
                }
            }
            out[ty * tw + tx] = sum / area;
        }
    }
    out
}

fn append_pair_frame(frame: &[u8], width: usize, height: usize, pair_k: usize, out: &mut Vec<u8>) {
    let pw = width / pair_k;
    let ph = height / pair_k;
    let area = (pair_k * pair_k) as f64;
    for py in 0..ph {
        let y0 = py * pair_k;
        for px in 0..pw {
            let x0 = px * pair_k;
            let mut r = 0u32;
            let mut g = 0u32;
            let mut b = 0u32;
            for dy in 0..pair_k {
                let row = ((y0 + dy) * width + x0) * 3;
                for dx in 0..pair_k {
                    let p = row + dx * 3;
                    r += frame[p] as u32;
                    g += frame[p + 1] as u32;
                    b += frame[p + 2] as u32;
                }
            }
            out.push(((r as f64) / area).round_ties_even().clamp(0.0, 255.0) as u8);
            out.push(((g as f64) / area).round_ties_even().clamp(0.0, 255.0) as u8);
            out.push(((b as f64) / area).round_ties_even().clamp(0.0, 255.0) as u8);
        }
    }
}

#[pyfunction]
#[pyo3(signature = (buf, n_frames, has_prev, prev_frac, width=320, height=180, thumb_k=5, pair_k=2, loose_delta=12.0, loose_frac=0.02, loose_ratio=2.0))]
#[allow(clippy::too_many_arguments)]
pub fn scan_rgb_batch(
    py: Python<'_>,
    buf: &Bound<'_, PyAny>,
    n_frames: usize,
    has_prev: bool,
    prev_frac: f64,
    width: usize,
    height: usize,
    thumb_k: usize,
    pair_k: usize,
    loose_delta: f64,
    loose_frac: f64,
    loose_ratio: f64,
) -> PyResult<(Vec<u8>, Vec<f64>, Vec<usize>, Vec<u8>, f64)> {
    if width == 0 || height == 0 || thumb_k == 0 || pair_k == 0 {
        return Err(PyValueError::new_err("dimensions and block sizes must be > 0"));
    }
    if width % thumb_k != 0 || height % thumb_k != 0 || width % pair_k != 0 || height % pair_k != 0 {
        return Err(PyValueError::new_err("dimensions must be divisible by thumb_k and pair_k"));
    }
    let frame_bytes = width * height * 3;
    let needed = (n_frames + 1) * frame_bytes;
    let view = PyBuffer::<u8>::get(buf)?;
    let mut data = view.to_vec(py)?;
    if data.len() < needed {
        return Err(PyValueError::new_err(format!(
            "buffer too small: need {needed} bytes for {n_frames}+1 frames, got {}",
            data.len()
        )));
    }
    if n_frames == 0 {
        return Ok((Vec::new(), Vec::new(), Vec::new(), Vec::new(), prev_frac));
    }
    data.truncate(needed);
    py.allow_threads(move || {
        let tw = width / thumb_k;
        let th = height / thumb_k;
        let thumb_cells = th * tw;
        let pw = width / pair_k;
        let ph = height / pair_k;
        let pair_frame_bytes = ph * pw * 3;

        let mut gbuf: Vec<Vec<f64>> = Vec::with_capacity(n_frames + 1);
        if has_prev {
            gbuf.push(frame_thumb(&data[0..frame_bytes], width, height, thumb_k));
        } else {
            gbuf.push(Vec::new());
        }
        let mut thumbs_out = Vec::with_capacity(n_frames * thumb_cells);
        for slot in 1..=n_frames {
            let f = &data[slot * frame_bytes..(slot + 1) * frame_bytes];
            let t = frame_thumb(f, width, height, thumb_k);
            for &v in &t {
                thumbs_out.push(v.round_ties_even().clamp(0.0, 255.0) as u8);
            }
            gbuf.push(t);
        }

        let lo = if has_prev { 1usize } else { 2usize };
        let mut diffs = Vec::with_capacity(n_frames);
        if !has_prev {
            diffs.push(0.0);
        }

        let mut hit_offsets = Vec::new();
        let mut pairs_out = Vec::new();
        let mut before = prev_frac;
        let mut next_prev_frac = prev_frac;

        for slot in lo..=n_frames {
            let cur = &data[slot * frame_bytes..(slot + 1) * frame_bytes];
            let old = &data[(slot - 1) * frame_bytes..slot * frame_bytes];
            let mut l1: u64 = 0;
            for (&c, &o) in cur.iter().zip(old.iter()) {
                l1 += c.abs_diff(o) as u64;
            }
            diffs.push((l1 as f64) / (frame_bytes as f64));

            let g_cur = &gbuf[slot];
            let g_old = &gbuf[slot - 1];
            let mut changed = 0usize;
            for (&gc, &go) in g_cur.iter().zip(g_old.iter()) {
                if (gc - go).abs() > loose_delta {
                    changed += 1;
                }
            }
            let frac = (changed as f64) / (thumb_cells as f64);
            if frac >= loose_frac && frac >= loose_ratio * before {
                hit_offsets.push(slot - 1);
                pairs_out.reserve(2 * pair_frame_bytes);
                append_pair_frame(old, width, height, pair_k, &mut pairs_out);
                append_pair_frame(cur, width, height, pair_k, &mut pairs_out);
            }
            before = frac;
            next_prev_frac = frac;
        }

        Ok((thumbs_out, diffs, hit_offsets, pairs_out, next_prev_frac))
    })
}
