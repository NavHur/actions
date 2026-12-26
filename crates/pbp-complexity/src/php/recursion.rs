//! PHP folds ASCII case for functions, methods and classes. Receiver and capture variables are case-sensitive.

use mago_syntax::cst::cst::{
    Assignment, ClassLikeMemberSelector, Closure, DirectVariable, Expression, Identifier, Variable,
};

use super::walk::{text, ungrouped};

/// The function a frame scores, as calls can reach it.
pub(super) enum Own {
    /// A named function, by its namespace-qualified name: `app\util\walk`.
    Function {
        qualified: String,
    },
    Method(OwnMethod),
    /// Any closure. `variable` is set only when it captures the variable it is assigned to by reference:
    /// `$f = function () use (&$f)`.
    Closure {
        variable: Option<String>,
    },
    /// An arrow function: it captures by value, before the assignment that names it.
    Arrow,
}

/// A method: `$this->name()`, `self::`, `static::`, or `Class::name()`; a constructor also through
/// `new Class` or `new self`.
pub(super) struct OwnMethod {
    name: String,
    class: String,
}

/// What a method is called on.
#[derive(Clone, Copy)]
pub(super) enum Receiver<'ast, 'arena> {
    /// `$object->method()`
    Object(&'ast Expression<'arena>),
    /// `Class::method()`
    Class(&'ast Expression<'arena>),
}

impl Own {
    pub(super) fn function(namespace: &str, name: &str) -> Own {
        Own::Function {
            qualified: qualify(namespace, name),
        }
    }

    pub(super) fn method(namespace: &str, class: &str, name: &str) -> Own {
        Own::Method(OwnMethod {
            name: name.to_ascii_lowercase(),
            class: qualify(namespace, class),
        })
    }

    /// Whether `function(...)` calls this function by its name, or this closure by its variable.
    pub(super) fn called_as_function(&self, function: &Expression, namespace: &str) -> bool {
        match (self, function) {
            (Own::Function { qualified }, Expression::Identifier(name)) => {
                symbol_name(name, namespace).as_ref() == Some(qualified)
            }
            (
                Own::Closure {
                    variable: Some(own),
                },
                called,
            ) => is_variable(called, own.as_bytes()),
            _ => false,
        }
    }

    /// Whether `receiver` and `selector` call this method; `own_self` says `self` and `$this` there
    /// name its class.
    pub(super) fn called_as_method(
        &self,
        receiver: Receiver,
        selector: &ClassLikeMemberSelector,
        namespace: &str,
        own_self: bool,
    ) -> bool {
        let (Own::Method(own), ClassLikeMemberSelector::Identifier(called)) = (self, selector)
        else {
            return false;
        };
        let owner = match receiver {
            Receiver::Object(object) => own_self && is_variable(object, b"$this"),
            Receiver::Class(Expression::Self_(_) | Expression::Static(_)) => own_self,
            Receiver::Class(class) => own.belongs_to(class, namespace),
        };
        owner && called.value.eq_ignore_ascii_case(own.name.as_bytes())
    }

    /// Whether `new class` runs this constructor; `own_self` says `self` there is its class.
    /// `new static` may build a subclass, so it does not count.
    pub(super) fn instantiated_by(
        &self,
        class: &Expression,
        namespace: &str,
        own_self: bool,
    ) -> bool {
        match self {
            Own::Method(own) if own.name == "__construct" => {
                (own_self && matches!(class, Expression::Self_(_)))
                    || own.belongs_to(class, namespace)
            }
            _ => false,
        }
    }
}

impl OwnMethod {
    /// Whether `class` names the class that declares this method.
    fn belongs_to(&self, class: &Expression, namespace: &str) -> bool {
        match class {
            Expression::Identifier(name) => {
                symbol_name(name, namespace).as_ref() == Some(&self.class)
            }
            _ => false,
        }
    }
}

/// Whether `expression` is the variable `name`, in any grouping parentheses. A class name is not
/// ungrouped like this: PHP reads `(Tree)` as a constant.
fn is_variable(expression: &Expression, name: &[u8]) -> bool {
    matches!(
        ungrouped(expression),
        Expression::Variable(Variable::Direct(variable)) if variable.name == name
    )
}

fn qualify(namespace: &str, name: &str) -> String {
    let qualified = if namespace.is_empty() {
        name.to_owned()
    } else {
        format!("{namespace}\\{name}")
    };
    qualified.to_ascii_lowercase()
}

/// The symbol a name resolves to. ceiling: a qualified name (`Sub\name`) goes through the
/// file's `use` imports, which are not tracked, so it never matches.
fn symbol_name(name: &Identifier, namespace: &str) -> Option<String> {
    let called = text(name.value()).to_ascii_lowercase();
    match name {
        Identifier::Local(_) => Some(qualify(namespace, &called)),
        Identifier::FullyQualified(_) => Some(called.trim_start_matches('\\').to_owned()),
        Identifier::Qualified(_) => called
            .strip_prefix("namespace\\")
            .map(|name| qualify(namespace, name)),
    }
}

/// The closure in `$f = function () use (&$f) { ... }`, and the variable it can call itself through.
pub(super) fn self_capture<'ast, 'arena>(
    assignment: &'ast Assignment<'arena>,
) -> Option<(&'ast Closure<'arena>, String)> {
    let Expression::Variable(Variable::Direct(variable)) = assignment.lhs else {
        return None;
    };
    let Expression::Closure(closure) = ungrouped(assignment.rhs) else {
        return None;
    };
    let captured = assignment.operator.is_assign() && captures_by_reference(closure, variable);
    captured.then(|| (closure, text(variable.name)))
}

fn captures_by_reference(closure: &Closure, variable: &DirectVariable) -> bool {
    closure.use_clause.as_ref().is_some_and(|clause| {
        clause
            .variables
            .iter()
            .any(|captured| captured.ampersand.is_some() && captured.variable.name == variable.name)
    })
}
