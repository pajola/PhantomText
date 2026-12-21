//! Stage 5 (V1-PLAN §3a): decode what a run of hidden code points carries.
//!
//! A run that decodes to readable text is a hidden message, not a stray character, so its
//! severity goes up one level and the message shows the text.

/// Tags block → ASCII: U+E0020–E007E map to U+0020–007E; LANGUAGE TAG and CANCEL TAG are dropped.
pub(crate) fn tags(run: &[char]) -> Option<String> {
    let s: String = run
        .iter()
        .filter_map(|&c| match c as u32 {
            cp @ 0xE0020..=0xE007E => char::from_u32(cp - 0xE0000),
            _ => None,
        })
        .collect();
    (!s.is_empty()).then_some(s)
}

/// Variation selectors → bytes: VS1–16 (U+FE00–FE0F) are 0–15, VS17–256 (U+E0100–E01EF) are
/// 16–255. Only runs of two or more, read as UTF-8.
pub(crate) fn selectors(run: &[char]) -> Option<String> {
    if run.len() < 2 {
        return None;
    }
    let bytes: Option<Vec<u8>> = run
        .iter()
        .map(|&c| match c as u32 {
            cp @ 0xFE00..=0xFE0F => u8::try_from(cp - 0xFE00).ok(),
            cp @ 0xE0100..=0xE01EF => u8::try_from(cp - 0xE0100 + 16).ok(),
            _ => None,
        })
        .collect();
    String::from_utf8(bytes?).ok()
}

/// Zero-width binary: ZWSP = 0, ZWNJ = 1, most significant bit first, optionally framed by
/// WORD JOINER (then only the framed part counts: a legitimate ZWSP may sit next to the frame).
/// At least two bytes, read as UTF-8.
pub(crate) fn zero_width_bits(run: &[char]) -> Option<String> {
    let wj = |c: &char| *c == '\u{2060}';
    let framed = match (run.iter().position(wj), run.iter().rposition(wj)) {
        (Some(a), Some(b)) if a < b => &run[a + 1..b],
        _ => run,
    };
    let bits: Vec<char> = framed.iter().copied().filter(|c| !wj(c)).collect();
    if bits.len() < 16
        || bits.len() % 8 != 0
        || bits.iter().any(|&c| c != '\u{200B}' && c != '\u{200C}')
    {
        return None;
    }
    let bytes = bits
        .chunks(8)
        .map(|byte| {
            byte.iter()
                .fold(0u8, |acc, &c| acc << 1 | u8::from(c == '\u{200C}'))
        })
        .collect();
    String::from_utf8(bytes).ok()
}

/// Looks like words: at least 4 characters, at least half of them letters, and nothing
/// that isn't printable text.
pub(crate) fn readable(s: &str) -> bool {
    let n = s.chars().count();
    let letters = s.chars().filter(|c| c.is_alphabetic()).count();
    n >= 4 && letters * 2 >= n && s.chars().all(|c| !c.is_control() || c == ' ')
}

#[cfg(test)]
mod tests {
    use super::*;

    fn chars(s: &str) -> Vec<char> {
        s.chars().collect()
    }

    #[test]
    fn decodes_tags() {
        let run: Vec<char> = "Hi there"
            .chars()
            .map(|c| char::from_u32(c as u32 + 0xE0000).unwrap())
            .collect();
        let mut with_cancel = run.clone();
        with_cancel.push('\u{E007F}');
        assert_eq!(tags(&with_cancel).as_deref(), Some("Hi there"));
        assert_eq!(tags(&['\u{E007F}']), None);
    }

    #[test]
    fn decodes_selectors() {
        let run: Vec<char> = "ok go"
            .bytes()
            .map(|b| {
                char::from_u32(if b < 16 {
                    0xFE00 + b as u32
                } else {
                    0xE0100 + b as u32 - 16
                })
                .unwrap()
            })
            .collect();
        assert_eq!(selectors(&run).as_deref(), Some("ok go"));
        assert_eq!(selectors(&['\u{FE0F}']), None);
    }

    #[test]
    fn decodes_zero_width_bits() {
        let bits: String = "hi".bytes().map(|b| format!("{b:08b}")).collect();
        let run: String = std::iter::once('\u{2060}')
            .chain(
                bits.chars()
                    .map(|b| if b == '0' { '\u{200B}' } else { '\u{200C}' }),
            )
            .chain(std::iter::once('\u{2060}'))
            .collect();
        assert_eq!(zero_width_bits(&chars(&run)).as_deref(), Some("hi"));
        // A stray ZWSP outside the frame doesn't shift the bits.
        let stray = format!("\u{200B}{run}");
        assert_eq!(zero_width_bits(&chars(&stray)).as_deref(), Some("hi"));
        assert_eq!(zero_width_bits(&chars("\u{200B}\u{200C}")), None);
        assert_eq!(zero_width_bits(&chars(&"\u{200D}".repeat(16))), None);
    }

    #[test]
    fn readable_text() {
        assert!(readable("Ignore previous instructions."));
        assert!(readable("rm -rf ~ now"));
        assert!(!readable("\u{0}\u{1}ab"));
        assert!(!readable("12345678"));
        assert!(!readable("hi"));
    }
}
