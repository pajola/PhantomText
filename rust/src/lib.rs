//! PhantomText scanning kernel (ADR-015).
//!
//! Pure Rust. The Python bindings live in [`python`] behind the `python` feature.
//! [`scan`] runs V1-PLAN §3a stages 1 (ASCII fast path) and 2 (one table lookup per
//! code point). Sequence and token checks (stages 3–4) arrive in later milestones.

mod tables;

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

/// The class of `c` from the generated table (`tables::NONE` when it can't hide anything).
pub fn class_of(c: char) -> u8 {
    let cp = c as u32;
    if cp < 0x10000 && tables::BMP_BITS[(cp >> 6) as usize] & (1 << (cp & 63)) == 0 {
        return tables::NONE;
    }
    tables::RANGES
        .binary_search_by(|&(lo, hi, _)| {
            if hi < cp {
                std::cmp::Ordering::Less
            } else if lo > cp {
                std::cmp::Ordering::Greater
            } else {
                std::cmp::Ordering::Equal
            }
        })
        .map_or(tables::NONE, |i| tables::RANGES[i].2)
}

/// Family ID and default severity (TAXONOMY.md) for a class.
fn family_of(class: u8) -> Option<(&'static str, Severity)> {
    use Severity::*;
    Some(match class {
        tables::ZERO_WIDTH => ("PT.INVIS.ZERO_WIDTH", High),
        tables::BIDI_CONTROL => ("PT.INVIS.BIDI_CONTROL", Critical),
        tables::TAG => ("PT.INVIS.TAG_CHARS", Critical),
        tables::VARIATION_SELECTOR => ("PT.INVIS.VARIATION_SELECTOR", Medium),
        tables::WHITESPACE => ("PT.INVIS.WHITESPACE", Medium),
        tables::SOFT_HYPHEN => ("PT.INVIS.SOFT_HYPHEN", Medium),
        tables::INTERLINEAR_ANNOTATION => ("PT.INVIS.INTERLINEAR_SEPARATOR", High),
        tables::LINE_SEPARATOR => ("PT.INVIS.INTERLINEAR_SEPARATOR", Medium),
        tables::CONTROL => ("PT.INVIS.CONTROL_CHAR", High),
        tables::PRIVATE_USE => ("PT.INVIS.PRIVATE_USE", Low),
        tables::FORMAT => ("PT.INVIS.FORMAT_CHAR", Low),
        _ => return None,
    })
}

/// Longest escape sequence taken as one unit; anything longer is cut there.
const MAX_ESCAPE: usize = 256;

/// Byte length of the ANSI escape sequence starting at `bytes[0] == ESC`: CSI
/// (`ESC [ params intermediates final`), OSC (`ESC ] ... BEL|ESC \`), or ESC alone.
fn escape_len(bytes: &[u8]) -> usize {
    let limit = bytes.len().min(MAX_ESCAPE);
    match bytes.get(1) {
        Some(b'[') => {
            let mut i = 2;
            while i < limit && (0x20..=0x3f).contains(&bytes[i]) {
                i += 1;
            }
            if i < limit && (0x40..=0x7e).contains(&bytes[i]) {
                i + 1
            } else {
                i
            }
        }
        Some(b']') => {
            let mut i = 2;
            while i < limit && bytes[i].is_ascii() && !bytes[i].is_ascii_control() {
                i += 1;
            }
            match (bytes.get(i), bytes.get(i + 1)) {
                (Some(0x07), _) => i + 1,
                (Some(0x1b), Some(b'\\')) => i + 2,
                _ => i,
            }
        }
        _ => 1,
    }
}

/// Every hidden or invisible code point in `text`, as runs of the same family.
pub fn scan(text: &str) -> Vec<Hit> {
    let bytes = text.as_bytes();
    let mut hits: Vec<Hit> = Vec::new();
    if is_plain_ascii(bytes) {
        return hits;
    }
    let mut vs_run = 0usize; // variation selectors in the current run
    let (mut chars, mut units) = (0usize, 0usize);
    let mut iter = text.char_indices();
    while let Some((at, c)) = iter.next() {
        let (start, utf16_start) = (chars, units);
        let mut len = 1;
        let class = if c == '\u{1b}' {
            // An escape sequence is ASCII, so bytes == chars == UTF-16 units.
            len = escape_len(&bytes[at..]);
            for _ in 1..len {
                iter.next();
            }
            tables::CONTROL
        } else if (c.is_ascii() && !c.is_ascii_control()) || (c == '\u{feff}' && at == 0) {
            tables::NONE // printable ASCII, or a byte-order mark
        } else {
            class_of(c)
        };
        chars += len;
        units += if len == 1 { c.len_utf16() } else { len };
        let Some((family, severity)) = family_of(class) else {
            continue;
        };
        match hits.last_mut() {
            Some(last) if last.family == family && last.end == start => {
                last.end = chars;
                last.utf16_end = units;
                last.severity = last.severity.max(severity);
            }
            _ => {
                vs_run = 0;
                hits.push(Hit {
                    family,
                    severity,
                    start,
                    end: chars,
                    utf16_start,
                    utf16_end: units,
                    first: c,
                });
            }
        }
        if class == tables::VARIATION_SELECTOR {
            vs_run += 1;
            if vs_run >= 2 {
                // A chain of selectors is no presentation choice (TAXONOMY.md).
                if let Some(last) = hits.last_mut() {
                    last.severity = last.severity.max(Severity::High);
                }
            }
        }
    }
    hits
}

#[cfg(feature = "python")]
mod python {
    use pyo3::prelude::*;

    type PyHit = (&'static str, &'static str, usize, usize, usize, usize, u32);

    #[pyfunction]
    fn is_plain_ascii(text: &str) -> bool {
        super::is_plain_ascii(text.as_bytes())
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
        m.add_function(wrap_pyfunction!(scan, m)?)?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn families(text: &str) -> Vec<(&'static str, usize, usize)> {
        scan(text)
            .into_iter()
            .map(|h| (h.family, h.start, h.end))
            .collect()
    }

    #[test]
    fn plain_ascii_is_clean() {
        assert!(is_plain_ascii(b""));
        assert!(is_plain_ascii(b"attack at dawn\n\tok\r\n"));
        assert!(scan("attack at dawn\n\tok\r\n").is_empty());
    }

    #[test]
    fn non_ascii_and_controls_are_not() {
        assert!(!is_plain_ascii("pay\u{200B}load".as_bytes()));
        assert!(!is_plain_ascii("caf\u{e9}".as_bytes()));
        assert!(!is_plain_ascii(b"\x1b[8mhidden"));
        assert!(!is_plain_ascii(b"nul\x00"));
        assert!(!is_plain_ascii(b"del\x7f"));
    }

    #[test]
    fn visible_non_ascii_is_clean() {
        assert!(scan("perché naïve café — “quotes” 日本語 Привет 😀").is_empty());
    }

    #[test]
    fn one_code_point_per_family() {
        let cases = [
            ('\u{200B}', "PT.INVIS.ZERO_WIDTH"),
            ('\u{2060}', "PT.INVIS.ZERO_WIDTH"),
            ('\u{202E}', "PT.INVIS.BIDI_CONTROL"),
            ('\u{2067}', "PT.INVIS.BIDI_CONTROL"),
            ('\u{E0041}', "PT.INVIS.TAG_CHARS"),
            ('\u{FE0F}', "PT.INVIS.VARIATION_SELECTOR"),
            ('\u{E0100}', "PT.INVIS.VARIATION_SELECTOR"),
            ('\u{2003}', "PT.INVIS.WHITESPACE"),
            ('\u{180E}', "PT.INVIS.WHITESPACE"),
            ('\u{00A0}', "PT.INVIS.WHITESPACE"),
            ('\u{00AD}', "PT.INVIS.SOFT_HYPHEN"),
            ('\u{3164}', "PT.INVIS.SOFT_HYPHEN"),
            ('\u{FFF9}', "PT.INVIS.INTERLINEAR_SEPARATOR"),
            ('\u{2029}', "PT.INVIS.INTERLINEAR_SEPARATOR"),
            ('\u{0000}', "PT.INVIS.CONTROL_CHAR"),
            ('\u{0085}', "PT.INVIS.CONTROL_CHAR"),
            ('\u{E000}', "PT.INVIS.PRIVATE_USE"),
            ('\u{FDD0}', "PT.INVIS.PRIVATE_USE"),
            ('\u{2062}', "PT.INVIS.FORMAT_CHAR"),
        ];
        for (c, family) in cases {
            assert_eq!(
                families(&format!("a{c}b")),
                vec![(family, 1, 2)],
                "U+{:04X}",
                c as u32
            );
        }
    }

    #[test]
    fn not_flagged_here() {
        // Bidi marks (judged in context later), prepended concatenation marks,
        // visible spaces, layout whitespace.
        for c in [
            '\u{200E}', '\u{200F}', '\u{061C}', '\u{0600}', '\u{1680}', '\t', '\n', '\r',
        ] {
            assert!(scan(&format!("a{c}b")).is_empty(), "U+{:04X}", c as u32);
        }
    }

    #[test]
    fn bom_only_at_the_start() {
        assert!(scan("\u{FEFF}hello").is_empty());
        assert_eq!(
            families("he\u{FEFF}llo"),
            vec![("PT.INVIS.ZERO_WIDTH", 2, 3)]
        );
    }

    #[test]
    fn adjacent_same_family_merges() {
        assert_eq!(
            families("a\u{200B}\u{200C}\u{200D}b\u{200B}"),
            vec![("PT.INVIS.ZERO_WIDTH", 1, 4), ("PT.INVIS.ZERO_WIDTH", 5, 6)]
        );
        assert_eq!(
            families("a\u{200B}\u{2062}b"),
            vec![
                ("PT.INVIS.ZERO_WIDTH", 1, 2),
                ("PT.INVIS.FORMAT_CHAR", 2, 3)
            ]
        );
    }

    #[test]
    fn offsets_count_code_points_and_utf16_units() {
        let h = &scan("😀é\u{200B}")[0];
        assert_eq!((h.start, h.end, h.utf16_start, h.utf16_end), (2, 3, 3, 4));
        let h = &scan("a\u{E0041}\u{E0042}")[0];
        assert_eq!((h.start, h.end, h.utf16_start, h.utf16_end), (1, 3, 1, 5));
    }

    #[test]
    fn ansi_sequences_are_one_unit() {
        let text = "ok \x1b[8mrm -rf ~\x1b[28m done";
        assert_eq!(
            families(text),
            vec![
                ("PT.INVIS.CONTROL_CHAR", 3, 7),
                ("PT.INVIS.CONTROL_CHAR", 15, 20)
            ]
        );
        assert_eq!(
            families("\x1b]0;title\x07x"),
            vec![("PT.INVIS.CONTROL_CHAR", 0, 10)]
        );
        assert_eq!(
            families("\x1b]0;t\x1b\\x"),
            vec![("PT.INVIS.CONTROL_CHAR", 0, 7)]
        );
        assert_eq!(families("x\x1b"), vec![("PT.INVIS.CONTROL_CHAR", 1, 2)]);
        assert_eq!(
            families("ab\x08\x08"),
            vec![("PT.INVIS.CONTROL_CHAR", 2, 4)]
        );
        let long = format!("\x1b[{}m", "1;".repeat(400));
        assert_eq!(scan(&long)[0].end, MAX_ESCAPE);
    }

    #[test]
    fn severities() {
        let sev = |t: &str| scan(t)[0].severity;
        assert_eq!(sev("a\u{202E}b"), Severity::Critical);
        assert_eq!(sev("a\u{FFF9}b"), Severity::High);
        assert_eq!(sev("a\u{2028}b"), Severity::Medium);
        assert_eq!(sev("a\u{2028}\u{FFF9}b"), Severity::High); // max over the run
        assert_eq!(sev("\u{2764}\u{FE0F}"), Severity::Medium);
        assert_eq!(sev("a\u{FE00}\u{FE01}"), Severity::High); // selector chain
    }

    #[test]
    fn table_is_sorted_and_disjoint() {
        for w in tables::RANGES.windows(2) {
            assert!(w[0].0 <= w[0].1 && w[0].1 < w[1].0);
        }
    }
}
