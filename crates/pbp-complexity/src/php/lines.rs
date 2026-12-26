//! Where PHP's lines start: after `\n`, `\r\n`, or a lone `\r`.

/// Offsets in `text` where lines start, the first at 0; a final line break starts an empty last line.
pub(super) fn starts(text: &str) -> impl Iterator<Item = usize> + '_ {
    let bytes = text.as_bytes();
    let after_breaks = (0..bytes.len()).filter_map(move |index| {
        let lone_return = bytes[index] == b'\r' && bytes.get(index + 1) != Some(&b'\n');
        (bytes[index] == b'\n' || lone_return).then_some(index + 1)
    });
    std::iter::once(0).chain(after_breaks)
}

/// The 1-based line that holds `offset`.
pub(super) fn line_of(source: &str, offset: usize) -> usize {
    starts(source).take_while(|&start| start <= offset).count()
}
