use std::collections::{HashMap, HashSet};
use std::fs;
use std::io::{Read, Write};

use flate2::read::GzDecoder;
use flate2::write::GzEncoder;
use flate2::Compression;
use pyo3::exceptions::{PyIOError, PyValueError};
use pyo3::prelude::*;
use quick_xml::events::Event;
use quick_xml::Reader;

#[derive(Clone, Copy)]
enum SpanEntry {
    Single {
        byte: (usize, usize),
        ch: (usize, usize),
    },
    Duplicate,
}

#[pyclass]
pub struct PrprojDoc {
    xml: String,
    oid_spans: HashMap<(String, String), SpanEntry>,
    uid_spans: HashMap<(String, String), SpanEntry>,
    by_id: HashMap<String, (usize, usize)>,
    by_tag: HashMap<String, Vec<(usize, usize)>>,
    blobs: HashMap<String, String>,
    max_oid: u64,
    max_node_id: u64,
    duplicate_oid_count: usize,
    dangling_refs: Vec<String>,
}

fn read_project_xml(path: &str) -> PyResult<String> {
    let raw = fs::read(path).map_err(|e| PyIOError::new_err(format!("failed to read {path}: {e}")))?;
    let bytes = if raw.len() >= 2 && raw[0] == 0x1f && raw[1] == 0x8b {
        let mut decoder = GzDecoder::new(raw.as_slice());
        let mut out = Vec::with_capacity(raw.len().saturating_mul(6));
        decoder
            .read_to_end(&mut out)
            .map_err(|e| PyIOError::new_err(format!("failed to gunzip {path}: {e}")))?;
        out
    } else {
        raw
    };
    String::from_utf8(bytes)
        .map_err(|e| PyValueError::new_err(format!("invalid UTF-8 in {path}: {e}")))
}

fn advance_chars(
    bytes: &[u8],
    cursor_byte: &mut usize,
    cursor_char: &mut usize,
    target_byte: usize,
) -> usize {
    if target_byte > *cursor_byte {
        let mut count = 0usize;
        for &b in &bytes[*cursor_byte..target_byte] {
            count += ((b & 0xc0) != 0x80) as usize;
        }
        *cursor_char += count;
        *cursor_byte = target_byte;
    }
    *cursor_char
}

fn record_span(
    map: &mut HashMap<(String, String), SpanEntry>,
    tag: &str,
    key: String,
    byte: (usize, usize),
    ch: (usize, usize),
) {
    let k = (tag.to_string(), key);
    match map.get_mut(&k) {
        Some(entry) => *entry = SpanEntry::Duplicate,
        None => {
            map.insert(k, SpanEntry::Single { byte, ch });
        }
    }
}

fn index_xml(xml: String) -> PyResult<PrprojDoc> {
    let mut reader = Reader::from_str(&xml);
    reader.config_mut().trim_text(false);

    let mut oid_spans: HashMap<(String, String), SpanEntry> = HashMap::new();
    let mut uid_spans: HashMap<(String, String), SpanEntry> = HashMap::new();
    let mut by_id: HashMap<String, (usize, usize)> = HashMap::new();
    let mut by_tag: HashMap<String, Vec<(usize, usize)>> = HashMap::new();
    let mut blobs: HashMap<String, String> = HashMap::new();
    let mut all_refs: HashSet<String> = HashSet::new();
    let mut unique_top_oids: HashSet<String> = HashSet::new();
    let mut total_top_oids: usize = 0;
    let mut max_oid: u64 = 0;
    let mut max_node_id: Option<u64> = None;

    let mut depth: usize = 0;
    struct TopOpen {
        start: usize,
        start_ch: usize,
        tag: String,
        oid: Option<String>,
        uid: Option<String>,
    }
    let mut current_top: Option<TopOpen> = None;

    let mut id_depth: Option<usize> = None;
    let mut id_buf = String::new();
    let mut blob_depth_and_hash: Option<(usize, String)> = None;
    let mut blob_buf = String::new();

    let xml_bytes = xml.as_bytes();
    let mut cursor_byte: usize = 0;
    let mut cursor_char: usize = 0;

    loop {
        let pos_before = reader.buffer_position() as usize;
        match reader.read_event() {
            Ok(Event::Start(e)) => {
                let tag_name = String::from_utf8_lossy(e.name().as_ref()).into_owned();
                let mut oid: Option<String> = None;
                let mut uid: Option<String> = None;
                let mut binary_hash: Option<String> = None;

                for attr_res in e.attributes() {
                    let attr = attr_res.map_err(|err| {
                        PyValueError::new_err(format!("XML attribute error: {err}"))
                    })?;
                    let k = attr.key.as_ref();
                    if k == b"ObjectID" || k == b"ObjectUID" || k == b"ObjectRef" || k == b"BinaryHash" {
                        let val = attr
                            .unescape_value()
                            .map_err(|err| PyValueError::new_err(format!("XML attr decode: {err}")))?
                            .into_owned();
                        if k == b"ObjectID" {
                            oid = Some(val);
                        } else if k == b"ObjectUID" {
                            uid = Some(val);
                        } else if k == b"ObjectRef" {
                            if !val.is_empty() {
                                all_refs.insert(val);
                            }
                        } else if k == b"BinaryHash" {
                            binary_hash = Some(val);
                        }
                    }
                }

                if depth == 1 {
                    let elem_start = if xml_bytes.get(pos_before) == Some(&b'<') {
                        pos_before
                    } else {
                        xml[pos_before..]
                            .find('<')
                            .map(|i| pos_before + i)
                            .unwrap_or(pos_before)
                    };
                    let start_ch = advance_chars(
                        xml_bytes,
                        &mut cursor_byte,
                        &mut cursor_char,
                        elem_start,
                    );
                    current_top = Some(TopOpen {
                        start: elem_start,
                        start_ch,
                        tag: tag_name.clone(),
                        oid,
                        uid,
                    });
                }

                depth += 1;

                if tag_name == "ID" && id_depth.is_none() {
                    id_depth = Some(depth);
                    id_buf.clear();
                } else if tag_name == "StartKeyframeValue" && blob_depth_and_hash.is_none() {
                    if let Some(h) = binary_hash {
                        blob_depth_and_hash = Some((depth, h));
                        blob_buf.clear();
                    }
                }
            }
            Ok(Event::Empty(e)) => {
                let elem_end = reader.buffer_position() as usize;
                let tag_name = String::from_utf8_lossy(e.name().as_ref()).into_owned();
                let mut oid: Option<String> = None;
                let mut uid: Option<String> = None;

                for attr_res in e.attributes() {
                    let attr = attr_res.map_err(|err| {
                        PyValueError::new_err(format!("XML attribute error: {err}"))
                    })?;
                    let k = attr.key.as_ref();
                    if k == b"ObjectID" || k == b"ObjectUID" || k == b"ObjectRef" {
                        let val = attr
                            .unescape_value()
                            .map_err(|err| PyValueError::new_err(format!("XML attr decode: {err}")))?
                            .into_owned();
                        if k == b"ObjectID" {
                            oid = Some(val);
                        } else if k == b"ObjectUID" {
                            uid = Some(val);
                        } else if k == b"ObjectRef" && !val.is_empty() {
                            all_refs.insert(val);
                        }
                    }
                }

                if depth == 1 {
                    let elem_start = if xml_bytes.get(pos_before) == Some(&b'<') {
                        pos_before
                    } else {
                        xml[pos_before..]
                            .find('<')
                            .map(|i| pos_before + i)
                            .unwrap_or(pos_before)
                    };
                    let start_ch = advance_chars(
                        xml_bytes,
                        &mut cursor_byte,
                        &mut cursor_char,
                        elem_start,
                    );
                    let end_ch = advance_chars(
                        xml_bytes,
                        &mut cursor_byte,
                        &mut cursor_char,
                        elem_end,
                    );
                    let span = (elem_start, elem_end);
                    let ch_span = (start_ch, end_ch);
                    by_tag.entry(tag_name.clone()).or_default().push(span);

                    if let Some(ref o) = oid {
                        if !o.is_empty() {
                            total_top_oids += 1;
                            unique_top_oids.insert(o.clone());
                            record_span(&mut oid_spans, &tag_name, o.clone(), span, ch_span);
                        }
                    }
                    if let Some(ref u) = uid {
                        if !u.is_empty() {
                            record_span(&mut uid_spans, &tag_name, u.clone(), span, ch_span);
                        }
                    }
                    let primary_key = oid.filter(|s| !s.is_empty()).or_else(|| uid.filter(|s| !s.is_empty()));
                    if let Some(key) = primary_key {
                        if key.bytes().all(|b| b.is_ascii_digit()) {
                            if let Ok(n) = key.parse::<u64>() {
                                max_oid = max_oid.max(n);
                            }
                        }
                        by_id.insert(key, span);
                    }
                }
            }
            Ok(Event::End(_)) => {
                let elem_end = reader.buffer_position() as usize;
                if id_depth == Some(depth) {
                    if !id_buf.is_empty() && id_buf.bytes().all(|b| b.is_ascii_digit()) {
                        if let Ok(n) = id_buf.parse::<u64>() {
                            if n < 4_000_000_000 {
                                max_node_id = Some(max_node_id.map_or(n, |m| m.max(n)));
                            }
                        }
                    }
                    id_depth = None;
                    id_buf.clear();
                }
                if let Some((bd, _)) = &blob_depth_and_hash {
                    if *bd == depth {
                        let (_, h) = blob_depth_and_hash.take().unwrap();
                        if blob_buf.bytes().any(|b| !b.is_ascii_whitespace()) {
                            blobs.insert(h, std::mem::take(&mut blob_buf));
                        } else {
                            blob_buf.clear();
                        }
                    }
                }
                depth = depth.saturating_sub(1);
                if depth == 1 {
                    if let Some(top) = current_top.take() {
                        let end_ch = advance_chars(
                            xml_bytes,
                            &mut cursor_byte,
                            &mut cursor_char,
                            elem_end,
                        );
                        let span = (top.start, elem_end);
                        let ch_span = (top.start_ch, end_ch);
                        by_tag.entry(top.tag.clone()).or_default().push(span);

                        if let Some(ref o) = top.oid {
                            if !o.is_empty() {
                                total_top_oids += 1;
                                unique_top_oids.insert(o.clone());
                                record_span(&mut oid_spans, &top.tag, o.clone(), span, ch_span);
                            }
                        }
                        if let Some(ref u) = top.uid {
                            if !u.is_empty() {
                                record_span(&mut uid_spans, &top.tag, u.clone(), span, ch_span);
                            }
                        }
                        let primary_key = top
                            .oid
                            .filter(|s| !s.is_empty())
                            .or_else(|| top.uid.filter(|s| !s.is_empty()));
                        if let Some(key) = primary_key {
                            if key.bytes().all(|b| b.is_ascii_digit()) {
                                if let Ok(n) = key.parse::<u64>() {
                                    max_oid = max_oid.max(n);
                                }
                            }
                            by_id.insert(key, span);
                        }
                    }
                }
            }
            Ok(Event::Text(e)) => {
                if id_depth == Some(depth) {
                    let s = e.unescape().map_err(|err| {
                        PyValueError::new_err(format!("XML text decode: {err}"))
                    })?;
                    id_buf.push_str(&s);
                } else if let Some((bd, _)) = blob_depth_and_hash {
                    if bd == depth {
                        let s = e.unescape().map_err(|err| {
                            PyValueError::new_err(format!("XML blob decode: {err}"))
                        })?;
                        blob_buf.push_str(&s);
                    }
                }
            }
            Ok(Event::CData(e)) => {
                if let Some((bd, _)) = blob_depth_and_hash {
                    if bd == depth {
                        let s = std::str::from_utf8(e.as_ref()).map_err(|err| {
                            PyValueError::new_err(format!("XML CDATA UTF-8: {err}"))
                        })?;
                        blob_buf.push_str(s);
                    }
                }
            }
            Ok(Event::Eof) => break,
            Ok(_) => {}
            Err(e) => {
                return Err(PyValueError::new_err(format!(
                    "XML parse error at byte {}: {e}",
                    reader.buffer_position()
                )));
            }
        }
    }

    let mut dangling_refs: Vec<String> = all_refs
        .into_iter()
        .filter(|r| !by_id.contains_key(r))
        .collect();
    dangling_refs.sort();

    Ok(PrprojDoc {
        xml,
        oid_spans,
        uid_spans,
        by_id,
        by_tag,
        blobs,
        max_oid,
        max_node_id: max_node_id.unwrap_or(1_000_000),
        duplicate_oid_count: total_top_oids.saturating_sub(unique_top_oids.len()),
        dangling_refs,
    })
}

#[pymethods]
impl PrprojDoc {
    #[staticmethod]
    pub fn open(py: Python<'_>, path: &str) -> PyResult<Self> {
        let path_owned = path.to_string();
        py.allow_threads(move || {
            let xml = read_project_xml(&path_owned)?;
            index_xml(xml)
        })
    }

    #[staticmethod]
    pub fn from_xml(py: Python<'_>, xml: String) -> PyResult<Self> {
        py.allow_threads(move || index_xml(xml))
    }

    #[getter]
    pub fn xml(&self) -> &str {
        &self.xml
    }

    #[getter]
    pub fn max_oid(&self) -> u64 {
        self.max_oid
    }

    #[getter]
    pub fn max_node_id(&self) -> u64 {
        self.max_node_id
    }

    #[getter]
    pub fn duplicate_oid_count(&self) -> usize {
        self.duplicate_oid_count
    }

    pub fn has_id(&self, key: &str) -> bool {
        self.by_id.contains_key(key)
    }

    pub fn get_object_xml(&self, key: &str) -> Option<&str> {
        self.by_id.get(key).map(|&(s, e)| &self.xml[s..e])
    }

    #[pyo3(signature = (tag, key, is_uid=false))]
    pub fn object_span(&self, tag: &str, key: &str, is_uid: bool) -> PyResult<(usize, usize)> {
        let map = if is_uid { &self.uid_spans } else { &self.oid_spans };
        let attr = if is_uid { "ObjectUID" } else { "ObjectID" };
        match map.get(&(tag.to_string(), key.to_string())) {
            Some(SpanEntry::Single { ch, .. }) => Ok(*ch),
            Some(SpanEntry::Duplicate) => Err(PyValueError::new_err(format!(
                "expected one <{tag} {attr}={key}>, found >1"
            ))),
            None => Err(PyValueError::new_err(format!(
                "expected one <{tag} {attr}={key}>, found 0"
            ))),
        }
    }

    #[pyo3(signature = (tag, key, is_uid=false))]
    pub fn object_text(&self, tag: &str, key: &str, is_uid: bool) -> PyResult<&str> {
        let map = if is_uid { &self.uid_spans } else { &self.oid_spans };
        let attr = if is_uid { "ObjectUID" } else { "ObjectID" };
        match map.get(&(tag.to_string(), key.to_string())) {
            Some(SpanEntry::Single { byte: (s, e), .. }) => Ok(&self.xml[*s..*e]),
            Some(SpanEntry::Duplicate) => Err(PyValueError::new_err(format!(
                "expected one <{tag} {attr}={key}>, found >1"
            ))),
            None => Err(PyValueError::new_err(format!(
                "expected one <{tag} {attr}={key}>, found 0"
            ))),
        }
    }

    pub fn tag_xmls(&self, tag: &str) -> Vec<&str> {
        match self.by_tag.get(tag) {
            Some(spans) => spans.iter().map(|&(s, e)| &self.xml[s..e]).collect(),
            None => Vec::new(),
        }
    }

    pub fn dangling_refs(&self) -> Vec<String> {
        self.dangling_refs.clone()
    }

    pub fn blobs(&self) -> HashMap<String, String> {
        self.blobs.clone()
    }
}

#[pyfunction]
pub fn read_gzip_str(py: Python<'_>, path: &str) -> PyResult<String> {
    let path_owned = path.to_string();
    py.allow_threads(move || read_project_xml(&path_owned))
}

#[pyfunction]
#[pyo3(signature = (path, data, level=1))]
pub fn write_gzip(py: Python<'_>, path: &str, data: &[u8], level: u32) -> PyResult<()> {
    let path_owned = path.to_string();
    let owned_data = data.to_vec();
    py.allow_threads(move || {
        let mut encoder = GzEncoder::new(Vec::with_capacity(owned_data.len() / 4), Compression::new(level.min(9)));
        encoder
            .write_all(&owned_data)
            .map_err(|e| PyIOError::new_err(format!("gzip compress failed: {e}")))?;
        let compressed = encoder
            .finish()
            .map_err(|e| PyIOError::new_err(format!("gzip finish failed: {e}")))?;
        if let Some(parent) = std::path::Path::new(&path_owned).parent() {
            if !parent.as_os_str().is_empty() {
                fs::create_dir_all(parent)
                    .map_err(|e| PyIOError::new_err(format!("mkdir failed: {e}")))?;
            }
        }
        fs::write(&path_owned, &compressed)
            .map_err(|e| PyIOError::new_err(format!("failed to write {path_owned}: {e}")))?;
        Ok(())
    })
}
