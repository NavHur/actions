//! Which calls reach the function a frame scores.

use ruff_python_ast::Expr;

use super::scope::{Binding, Scopes};

pub struct Own {
    /// The name a bare call uses and the scope binding it, for a `def` or a `name = lambda`.
    pub name: Option<(String, Binding)>,
}

impl Own {
    /// Whether calling `func` from the walk's position, with `scopes` open, calls this function.
    pub fn calls_itself(&self, scopes: &Scopes, func: &Expr) -> bool {
        let Expr::Name(called) = func else {
            return false;
        };
        self.name_calls_itself(scopes, called.id.as_str())
    }

    /// `name(...)`: the function's own binding.
    fn name_calls_itself(&self, scopes: &Scopes, called: &str) -> bool {
        let reaches = |(name, binding): &(String, Binding)| {
            name == called && scopes.resolve(called) == *binding
        };
        self.name.as_ref().is_some_and(reaches)
    }
}
