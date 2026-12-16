//! Which calls reach the function a frame scores.

use ruff_python_ast::{Expr, ExprAttribute};

use super::scope::{Binding, BoundName, Scopes};

pub struct Own {
    /// The function's own scope.
    pub scope: Binding,
    pub identity: Identity,
}

pub enum Identity {
    Named(Vec<BoundName>),
    Method(Method),
    Anonymous,
}

pub struct Method {
    pub name: String,
    /// The first parameter, when calls through it reach the method.
    pub receiver: Option<String>,
    /// The class's name and the scope binding it.
    pub class: BoundName,
    /// `__init__` or `__new__`, which a call of the class reaches.
    pub constructor: bool,
}

impl Own {
    /// Whether calling `func` from the walk's position, with `scopes` open, calls this function.
    pub fn calls_itself(&self, scopes: &Scopes, func: &Expr) -> bool {
        match func {
            Expr::Name(called) => self.name_calls_itself(scopes, called.id.as_str()),
            Expr::Attribute(attribute) => self.attribute_calls_itself(scopes, attribute),
            _ => false,
        }
    }

    /// `name(...)`: the function's own binding, or a constructor's class.
    fn name_calls_itself(&self, scopes: &Scopes, called: &str) -> bool {
        let reaches =
            |target: &BoundName| target.name == called && scopes.resolve(called) == target.binding;
        match &self.identity {
            Identity::Named(names) => names.iter().any(reaches),
            Identity::Method(method) => method.constructor && reaches(&method.class),
            Identity::Anonymous => false,
        }
    }

    /// `owner.name(...)`: a method through its receiver or its class.
    fn attribute_calls_itself(&self, scopes: &Scopes, attribute: &ExprAttribute) -> bool {
        let (Identity::Method(method), Expr::Name(owner)) = (&self.identity, &*attribute.value)
        else {
            return false;
        };
        let owner = owner.id.as_str();
        let binding = scopes.resolve(owner);
        let through_receiver = method.receiver.as_deref() == Some(owner) && binding == self.scope;
        let through_class = method.class.name == owner && binding == method.class.binding;
        method.name == attribute.attr.as_str() && (through_receiver || through_class)
    }
}
