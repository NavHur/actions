//! Which calls reach the function a frame scores.

use ruff_python_ast::{Expr, ExprAttribute};

use super::scope::{Binding, Scopes};

pub struct Own {
    /// The function's own scope.
    pub scope: Binding,
    /// The name a bare call uses and the scope binding it, for a `def` or a `name = lambda`.
    pub name: Option<(String, Binding)>,
    pub method: Option<Method>,
}

pub struct Method {
    pub name: String,
    /// The first parameter, when calls through it reach the method.
    pub receiver: Option<String>,
    /// The class's name and the scope binding it.
    pub class: (String, Binding),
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
        let reaches = |(name, binding): &(String, Binding)| {
            name == called && scopes.resolve(called) == *binding
        };
        let by_name = self.name.as_ref().is_some_and(reaches);
        let by_class = (self.method.as_ref())
            .is_some_and(|method| method.constructor && reaches(&method.class));
        by_name || by_class
    }

    /// `owner.name(...)`: a method through its receiver or its class.
    fn attribute_calls_itself(&self, scopes: &Scopes, attribute: &ExprAttribute) -> bool {
        let (Some(method), Expr::Name(owner)) = (&self.method, &*attribute.value) else {
            return false;
        };
        let owner = owner.id.as_str();
        let binding = scopes.resolve(owner);
        let through_receiver = method.receiver.as_deref() == Some(owner) && binding == self.scope;
        let (class, class_binding) = &method.class;
        let through_class = class == owner && binding == *class_binding;
        method.name == attribute.attr.as_str() && (through_receiver || through_class)
    }
}
