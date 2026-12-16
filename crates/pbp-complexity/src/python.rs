//! Score Python functions; ported function for function from pedro-best-practices' complexity_python.py,
//! which this crate replaced, with exact parity.
//!
//! Language mappings:
//! - `elif` is an else-if (+1 flat); `else` on if, for, and while is +1 flat.
//! - `try`, `else` on try, and `finally` are free; each `except` is structural.
//! - `match` is one structural increment; each non-wildcard `case` is a cyclomatic decision, and a case
//!   guard adds 1 to both metrics.
//! - Comprehensions: each `if` clause and each `for` clause after the first add 1 to both metrics; the first
//!   `for` adds 1 to cyclomatic only.
//! - Recursion (once per function): a call whose name resolves, by Python's scope rules (scope.rs), to the
//!   binding the function's `def`, or a `name = lambda` assignment, created. A method also reaches itself
//!   through its first parameter (`self`, `cls`) unless it is a `staticmethod` or rebinds it, and through
//!   its class's binding (`Walker.walk`); `__init__` and `__new__` through a call of the class.
//!
//! A file is rejected exactly when CPython 3.15's `ast.parse` rejects it; see syntax.rs.

mod recursion;
mod scope;
mod source;
mod syntax;
mod walk;

use crate::scorer::Function;

pub fn analyze(source: &str) -> Result<Vec<Function>, String> {
    let source = source::universal_newlines(source);
    let parsed = syntax::parse(&source)?;
    let lines = source::Lines::new(&source);
    let mut analyzer = walk::Analyzer::new(&lines, parsed.tokens());
    analyzer.body(parsed.suite());
    Ok(analyzer.finish())
}
