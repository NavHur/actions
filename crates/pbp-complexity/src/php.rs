//! Score PHP functions, parsed with mago; see scorer.rs for the metrics.
//!
//! A file PHP's parser rejects is reported as an error, as PHP's ParseError is: mago's parser decides
//! (syntax.rs), plus the grammar rules it leaves to later analysis (grammar.rs) and PHP's heredoc
//! indentation (heredoc.rs). walk.rs scores the tree of any other file. Language mappings:
//! - `elseif` and `else if` are else-ifs (+1 flat); `else` is +1 flat; the alternative syntax
//!   (`if (...):` ... `endif;`) scores the same.
//! - `switch` and `match` are one structural increment each; every `case` and every non-default `match`
//!   condition is a cyclomatic decision.
//! - `&&`/`and`, `||`/`or`, and `xor` form operator runs. Grouping parentheses continue a chain; any other
//!   operator between two chains, as in `($a && $b) == ($c && $d)`, keeps them apart. `??`, `??=`, and the
//!   short ternary `?:` are shorthand: cyclomatic decisions, cognitively free.
//! - `break N`/`continue N` with N > 1 and `goto` are +1 flat, like labeled jumps.
//! - Closures and arrow functions nest like any nested function. Recursion (recursion.rs): a call that
//!   resolves to the function itself, compared case-insensitively as PHP does. A function's name reaches it
//!   unqualified, fully qualified, or through `namespace\`; a method through `$this->`, `self::`,
//!   `static::`, or its class's name, and a constructor also through `new self` or `new Class`; a closure
//!   assigned to `$f` through `$f()` when it captures `&$f`.
//! - Parameter defaults and the values of properties and class constants score in the enclosing scope, so a
//!   closure there is a function of its own. Attributes and enum case values are not scored.

mod grammar;
mod heredoc;
mod lines;
mod modifiers;
mod recursion;
mod syntax;
mod walk;

use mago_allocator::LocalArena;

use crate::scorer::Function;

/// Score every function in a PHP file, or fail with its syntax error.
pub fn analyze(source: &str) -> Result<Vec<Function>, String> {
    let arena = LocalArena::new();
    let program = syntax::parse(&arena, source)?;
    heredoc::check(source, program)?;
    Ok(walk::score(source, program))
}
