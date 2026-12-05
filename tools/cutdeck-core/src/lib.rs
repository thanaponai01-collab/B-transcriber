use pyo3::prelude::*;

mod ocr;
mod prproj;
mod scan;

#[pymodule]
fn cutdeck_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", "0.1.0")?;
    m.add_class::<prproj::PrprojDoc>()?;
    m.add_function(wrap_pyfunction!(prproj::read_gzip_str, m)?)?;
    m.add_function(wrap_pyfunction!(prproj::write_gzip, m)?)?;
    m.add_function(wrap_pyfunction!(ocr::ocr_rgba, m)?)?;
    m.add_function(wrap_pyfunction!(scan::scan_rgb_batch, m)?)?;
    Ok(())
}
