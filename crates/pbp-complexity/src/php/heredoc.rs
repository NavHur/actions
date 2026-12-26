//! Heredoc and nowdoc indentation, which PHP's lexer checks and mago's does not: every body line must be
//! indented at least as far as the closing marker, with tabs or spaces but not both. Blank lines and lines
//! that start inside an `{$...}` interpolation are exempt.

use mago_span::HasSpan;
use mago_syntax::cst::Program;
use mago_syntax::cst::cst::{DocumentString, StringPart};
use mago_syntax::walker::Walker;

use super::lines::{self, line_of};

/// Fail with the first document in `program`, the tree of `source`, whose body PHP refuses.
pub fn check(source: &str, program: &Program) -> Result<(), String> {
    let mut checked = Ok(());
    Documents { source }.walk_program(program, &mut checked);
    checked
}

struct Documents<'s> {
    source: &'s str,
}

impl<'ast, 'arena> Walker<'ast, 'arena, Result<(), String>> for Documents<'_> {
    /// On the way out, since PHP finishes lexing a document inside another's interpolation first.
    fn walk_out_document_string(
        &self,
        document: &'ast DocumentString<'arena>,
        checked: &mut Result<(), String>,
    ) {
        if checked.is_ok() {
            *checked = check_document(self.source, document);
        }
    }
}

/// Check a document's body against the indentation of its closing marker.
fn check_document(source: &str, document: &DocumentString) -> Result<(), String> {
    let body_start = document.open.end.offset as usize;
    let end_offset = document.close.start.offset as usize;
    let end = &source[end_offset..document.close.end.offset as usize];
    let indentation = &end[..end.len() - end.trim_start_matches([' ', '\t']).len()];
    let Some(unit) = indentation.chars().next() else {
        return Ok(());
    };
    if indentation.chars().any(|c| c != unit) {
        return Err(mixed(source, end_offset));
    }
    let body = &source[body_start..end_offset];
    // The start past the body's final line break is the marker's line.
    let body_lines = lines::starts(body).filter(|&start| start < body.len());
    for start in body_lines.map(|start| body_start + start) {
        if !interpolated(document, start) {
            check_line(source, start, unit, indentation.len())?;
        }
    }
    Ok(())
}

/// Whether `offset` is inside an interpolation rather than at its start.
fn interpolated(document: &DocumentString, offset: usize) -> bool {
    document
        .parts
        .iter()
        .filter(|part| !matches!(part, StringPart::Literal(_)))
        .map(HasSpan::span)
        .any(|span| (span.start.offset as usize) < offset && offset < span.end.offset as usize)
}

fn check_line(source: &str, start: usize, unit: char, width: usize) -> Result<(), String> {
    let line = &source[start..];
    let mut indent = 0;
    for c in line
        .chars()
        .take(width)
        .take_while(|c| matches!(c, ' ' | '\t'))
    {
        if c != unit {
            return Err(mixed(source, start));
        }
        indent += 1;
    }
    let blank = matches!(line[indent..].chars().next(), Some('\n' | '\r') | None);
    if indent < width && !blank {
        let line_number = line_of(source, start);
        return Err(format!(
            "ParseError: Invalid body indentation level (expecting an indentation level of at least {width}) on line {line_number}"
        ));
    }
    Ok(())
}

fn mixed(source: &str, offset: usize) -> String {
    let line = line_of(source, offset);
    format!("ParseError: Invalid indentation - tabs and spaces cannot be mixed on line {line}")
}
