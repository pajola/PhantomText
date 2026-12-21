//! PhantomText scanning kernel (ADR-015).
//!
//! Pure Rust. The Python bindings live in [`python`] behind the `python` feature.

/// Stage 1 fast path (V1-PLAN §3a): `true` when every byte is printable ASCII or
/// `\t`, `\n`, `\r`. No detection family can fire on such input, so a scan can
/// return clean without looking further.
pub fn is_plain_ascii(bytes: &[u8]) -> bool {
    bytes
        .iter()
        .all(|&b| matches!(b, b'\t' | b'\n' | b'\r' | 0x20..=0x7e))
}

#[cfg(feature = "python")]
mod python {
    use pyo3::prelude::*;

    #[pyfunction]
    fn is_plain_ascii(text: &str) -> bool {
        super::is_plain_ascii(text.as_bytes())
    }

    #[pymodule]
    fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
        m.add("KERNEL_VERSION", env!("CARGO_PKG_VERSION"))?;
        m.add_function(wrap_pyfunction!(is_plain_ascii, m)?)?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::is_plain_ascii;

    #[test]
    fn plain_ascii_is_clean() {
        assert!(is_plain_ascii(b""));
        assert!(is_plain_ascii(b"attack at dawn\n\tok\r\n"));
    }

    #[test]
    fn non_ascii_and_controls_are_not() {
        assert!(!is_plain_ascii("pay\u{200B}load".as_bytes()));
        assert!(!is_plain_ascii("caf\u{e9}".as_bytes()));
        assert!(!is_plain_ascii(b"\x1b[8mhidden"));
        assert!(!is_plain_ascii(b"nul\x00"));
        assert!(!is_plain_ascii(b"del\x7f"));
    }
}
