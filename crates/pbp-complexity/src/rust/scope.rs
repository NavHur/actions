//! Which function a call names: the forms that reach the function each frame scores.

use syn::Expr;

/// The function a frame scores, as calls can reach it.
pub enum Own {
    /// A free `fn`, by its name.
    Function { name: String },
    /// An `impl` or `trait` method: `self.name`, `Self::name`, or `Owner::name`.
    Method { name: String, owner: String },
    /// A closure: nothing names it.
    Closure,
}

/// One function body being walked.
pub struct Frame {
    own: Own,
}

impl Frame {
    pub fn new(own: Own) -> Self {
        Frame { own }
    }

    /// Whether calling `func` calls this function.
    pub fn calls_itself(&self, func: &Expr) -> bool {
        let Expr::Path(path) = func else {
            return false;
        };
        let segments: Vec<String> = path
            .path
            .segments
            .iter()
            .map(|segment| segment.ident.to_string())
            .collect();
        match (&self.own, segments.as_slice()) {
            (Own::Function { name }, [called]) => called == name,
            (Own::Method { name, owner }, [ty, called]) => {
                called == name && (ty == "Self" || ty == owner)
            }
            _ => false,
        }
    }

    /// Whether `receiver.method(..)` calls this function.
    pub fn method_calls_itself(&self, receiver: &Expr, method: &str) -> bool {
        let Own::Method { name, .. } = &self.own else {
            return false;
        };
        name == method && matches!(receiver, Expr::Path(path) if path.path.is_ident("self"))
    }
}
