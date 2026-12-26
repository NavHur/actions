//! Score PHP functions; see scorer.rs for the metrics. Ported from pedro-best-practices'
//! complexity_php.py, which this crate replaced, with exact parity.
//!
//! mago's lexer tokenizes each file into the stream `PhpToken::tokenize($source, TOKEN_PARSE)` yields
//! (tokens.rs), and a parser ported line for line from that analyzer walks it into statements and
//! expressions. A file PHP's parser rejects is reported as an error, as PHP's ParseError is: mago's parser
//! decides (syntax.rs), plus the grammar rules it leaves to later analysis (grammar.rs) and PHP's heredoc
//! indentation (heredoc.rs). Language mappings:
//! - `elseif` and `else if` are else-ifs (+1 flat); `else` is +1 flat; the alternative syntax
//!   (`if (...):` ... `endif;`) scores the same.
//! - `switch` and `match` are one structural increment each; every `case` and every non-default `match`
//!   condition is a cyclomatic decision.
//! - `&&`/`and`, `||`/`or`, and `xor` form operator runs. `??`, `??=`, and the short ternary `?:` are
//!   shorthand: cyclomatic decisions, cognitively free.
//! - `break N`/`continue N` with N > 1 and `goto` are +1 flat, like labeled jumps.
//! - Closures and arrow functions nest like any nested function. Recursion (recursion.rs): a call that
//!   resolves to the function itself, compared case-insensitively as PHP does. A function's name reaches it
//!   unqualified, fully qualified, or through `namespace\`; a method through `$this->`, `self::`,
//!   `static::`, or its class's name, and a constructor also through `new self` or `new Class`; a closure
//!   assigned to `$f` through `$f()` when it captures `&$f`.

mod control;
mod declarations;
mod expressions;
mod grammar;
mod heredoc;
mod modifiers;
mod names;
mod parser;
mod recursion;
mod syntax;
pub mod tokens;

use mago_allocator::LocalArena;

use crate::scorer::Function;

/// Score every function in a PHP file, or fail with its syntax error.
pub fn analyze(source: &str) -> Result<Vec<Function>, String> {
    let arena = LocalArena::new();
    let program = syntax::parse(&arena, source)?;
    heredoc::check(source, program)?;
    let tokens = tokens::tokenize(source)?;
    parser::Parser::new(tokens).run()
}
