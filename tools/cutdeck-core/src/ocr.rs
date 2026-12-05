use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;

#[cfg(windows)]
use windows::{
    Graphics::Imaging::{BitmapPixelFormat, SoftwareBitmap},
    Media::Ocr::OcrEngine,
    Security::Cryptography::CryptographicBuffer,
};

#[cfg(windows)]
#[pyfunction]
pub fn ocr_rgba(
    py: Python<'_>,
    rgba: &[u8],
    width: u32,
    height: u32,
) -> PyResult<Vec<Vec<(String, i32, i32, i32, i32)>>> {
    if width == 0 || height == 0 {
        return Err(PyValueError::new_err("image width and height must be > 0"));
    }
    let expected = (width as usize)
        .checked_mul(height as usize)
        .and_then(|px| px.checked_mul(4))
        .ok_or_else(|| PyValueError::new_err("image dimensions overflow"))?;
    if rgba.len() != expected {
        return Err(PyValueError::new_err(format!(
            "expected {expected} RGBA bytes for {width}x{height}, got {}",
            rgba.len()
        )));
    }

    let bytes = rgba.to_vec();
    py.allow_threads(move || {
        let buf = CryptographicBuffer::CreateFromByteArray(&bytes)
            .map_err(|e| PyRuntimeError::new_err(format!("CryptographicBuffer failed: {e}")))?;
        let bmp = SoftwareBitmap::CreateCopyFromBuffer(
            &buf,
            BitmapPixelFormat::Rgba8,
            width as i32,
            height as i32,
        )
        .map_err(|e| PyRuntimeError::new_err(format!("SoftwareBitmap failed: {e}")))?;

        let engine = OcrEngine::TryCreateFromUserProfileLanguages()
            .map_err(|e| PyRuntimeError::new_err(format!("OcrEngine init failed: {e}")))?;
        let op = engine
            .RecognizeAsync(&bmp)
            .map_err(|e| PyRuntimeError::new_err(format!("RecognizeAsync start failed: {e}")))?;
        let res = op
            .get()
            .map_err(|e| PyRuntimeError::new_err(format!("RecognizeAsync wait failed: {e}")))?;

        let lines = res
            .Lines()
            .map_err(|e| PyRuntimeError::new_err(format!("OCR Lines failed: {e}")))?;
        let n_lines = lines
            .Size()
            .map_err(|e| PyRuntimeError::new_err(format!("OCR Lines.Size failed: {e}")))?;

        let mut out = Vec::with_capacity(n_lines as usize);
        for i in 0..n_lines {
            let line = lines
                .GetAt(i)
                .map_err(|e| PyRuntimeError::new_err(format!("OCR Lines.GetAt failed: {e}")))?;
            let words = line
                .Words()
                .map_err(|e| PyRuntimeError::new_err(format!("OCR Words failed: {e}")))?;
            let n_words = words
                .Size()
                .map_err(|e| PyRuntimeError::new_err(format!("OCR Words.Size failed: {e}")))?;
            let mut row = Vec::with_capacity(n_words as usize);
            for j in 0..n_words {
                let wd = words
                    .GetAt(j)
                    .map_err(|e| PyRuntimeError::new_err(format!("OCR Words.GetAt failed: {e}")))?;
                let text = wd
                    .Text()
                    .map_err(|e| PyRuntimeError::new_err(format!("OCR Word.Text failed: {e}")))?
                    .to_string_lossy();
                let rect = wd
                    .BoundingRect()
                    .map_err(|e| PyRuntimeError::new_err(format!("OCR BoundingRect failed: {e}")))?;
                row.push((
                    text,
                    rect.X as i32,
                    rect.Y as i32,
                    rect.Width as i32,
                    rect.Height as i32,
                ));
            }
            if !row.is_empty() {
                out.push(row);
            }
        }
        Ok(out)
    })
}

#[cfg(not(windows))]
#[pyfunction]
pub fn ocr_rgba(
    _rgba: &[u8],
    _width: u32,
    _height: u32,
) -> PyResult<Vec<Vec<(String, i32, i32, i32, i32)>>> {
    Err(PyRuntimeError::new_err("WinRT OCR is only supported on Windows"))
}
