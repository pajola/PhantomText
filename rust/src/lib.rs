//! PhantomText scanning kernel (ADR-015).
//!
//! Pure Rust. The Python bindings live in [`python`] behind the `python` feature.
//! [`scan`] runs V1-PLAN §3a stages 1–4: ASCII fast path, one table lookup per code
//! point, sequence guards, and token checks. See `scan.rs`.

mod scan;
mod tables;

pub use scan::scan;
pub use tables::UNICODE_VERSION;

/// Impact if a hit is real. Values match `phantomtext.Severity` (TAXONOMY.md).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Severity {
    Low,
    Medium,
    High,
    Critical,
}

impl Severity {
    pub fn as_str(self) -> &'static str {
        match self {
            Severity::Low => "Low",
            Severity::Medium => "Medium",
            Severity::High => "High",
            Severity::Critical => "Critical",
        }
    }
}

/// One run of adjacent code points of the same family.
///
/// Offsets are half-open: `start`/`end` count code points (Python `str` indices),
/// `utf16_start`/`utf16_end` count UTF-16 code units.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Hit {
    pub family: &'static str,
    pub severity: Severity,
    pub start: usize,
    pub end: usize,
    pub utf16_start: usize,
    pub utf16_end: usize,
    /// The run's first code point, for the message.
    pub first: char,
}

/// Stage 1 fast path (V1-PLAN §3a): `true` when every byte is printable ASCII or
/// `\t`, `\n`, `\r`. No detection family can fire on such input, so a scan can
/// return clean without looking further.
pub fn is_plain_ascii(bytes: &[u8]) -> bool {
    bytes
        .iter()
        .all(|&b| matches!(b, b'\t' | b'\n' | b'\r' | 0x20..=0x7e))
}

/// Everything the kernel knows about one code point.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub(crate) struct Entry {
    pub class: u8,
    pub script: u8,
    pub flags: u8,
}

const BLOCK: usize = 128;

/// Two-level lookup table over all code points, built once from the generated ranges:
/// `blocks[index[cp / 128]][cp % 128]`. Identical blocks are stored once.
struct Trie {
    index: Vec<u16>,
    blocks: Vec<[Entry; BLOCK]>,
}

fn build_trie() -> Trie {
    let mut entries = vec![Entry::default(); 0x110000];
    for e in entries.iter_mut() {
        e.script = tables::SC_UNKNOWN;
    }
    for &(lo, hi, class) in tables::RANGES {
        for e in &mut entries[lo as usize..=hi as usize] {
            e.class = class;
        }
    }
    for &(lo, hi, script, flags) in tables::PROPS {
        for e in &mut entries[lo as usize..=hi as usize] {
            e.script = script;
            e.flags = flags;
        }
    }
    let mut seen = std::collections::HashMap::new();
    let mut trie = Trie {
        index: Vec::new(),
        blocks: Vec::new(),
    };
    for chunk in entries.chunks_exact(BLOCK) {
        let block: [Entry; BLOCK] = chunk.try_into().expect("exact chunk");
        let id = *seen.entry(block).or_insert_with(|| {
            trie.blocks.push(block);
            trie.blocks.len() - 1
        });
        trie.index
            .push(u16::try_from(id).expect("fewer than 65536 distinct blocks"));
    }
    trie
}

pub(crate) fn lookup(c: char) -> Entry {
    static TRIE: std::sync::OnceLock<Trie> = std::sync::OnceLock::new();
    let trie = TRIE.get_or_init(build_trie);
    let cp = c as usize;
    trie.blocks[trie.index[cp / BLOCK] as usize][cp % BLOCK]
}

#[cfg(test)]
fn range_lookup<T: Copy>(table: &[(u32, u32, T)], cp: u32) -> Option<T> {
    table
        .binary_search_by(|&(lo, hi, _)| {
            if hi < cp {
                std::cmp::Ordering::Less
            } else if lo > cp {
                std::cmp::Ordering::Greater
            } else {
                std::cmp::Ordering::Equal
            }
        })
        .ok()
        .map(|i| table[i].2)
}

/// The stage 2 class of `c` (`tables::NONE` when it can't hide anything).
pub fn class_of(c: char) -> u8 {
    lookup(c).class
}

/// `(script, flags)` of `c`; flags are the `tables::LETTER`.. bits.
pub fn props_of(c: char) -> (u8, u8) {
    let e = lookup(c);
    (e.script, e.flags)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn trie_matches_the_generated_ranges() {
        for cp in 0..0x110000u32 {
            let Some(c) = char::from_u32(cp) else {
                continue;
            };
            let class = range_lookup(tables::RANGES, cp).unwrap_or(tables::NONE);
            let props = tables::PROPS
                .iter()
                .find(|&&(lo, hi, _, _)| lo <= cp && cp <= hi)
                .map_or((tables::SC_UNKNOWN, 0), |&(_, _, s, f)| (s, f));
            if cp % 4096 == 0 || class != tables::NONE || props != (tables::SC_UNKNOWN, 0) {
                assert_eq!((class_of(c), props_of(c)), (class, props), "U+{cp:04X}");
            }
        }
    }
}

#[cfg(feature = "python")]
mod python {
    use pyo3::prelude::*;

    type PyHit = (&'static str, &'static str, usize, usize, usize, usize, u32);

    #[pyfunction]
    fn is_plain_ascii(text: &str) -> bool {
        super::is_plain_ascii(text.as_bytes())
    }

    /// The stage 2 class ID of one code point (for tests against the generator).
    #[pyfunction]
    fn class_of(cp: u32) -> u8 {
        char::from_u32(cp).map_or(super::tables::PRIVATE_USE, super::class_of)
    }

    /// `(family, severity, start, end, utf16_start, utf16_end, first_code_point)` per run.
    #[pyfunction]
    fn scan(py: Python<'_>, text: &str) -> Vec<PyHit> {
        let hits = py.detach(|| super::scan(text));
        hits.into_iter()
            .map(|h| {
                let sev = h.severity.as_str();
                (
                    h.family,
                    sev,
                    h.start,
                    h.end,
                    h.utf16_start,
                    h.utf16_end,
                    h.first as u32,
                )
            })
            .collect()
    }

    #[pymodule]
    fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
        m.add("KERNEL_VERSION", env!("CARGO_PKG_VERSION"))?;
        m.add("UNICODE_VERSION", super::UNICODE_VERSION)?;
        m.add_function(wrap_pyfunction!(is_plain_ascii, m)?)?;
        m.add_function(wrap_pyfunction!(class_of, m)?)?;
        m.add_function(wrap_pyfunction!(scan, m)?)?;
        Ok(())
    }
}
