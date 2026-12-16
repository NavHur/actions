//! Which function a call names. PHP resolves function, method, and class names case-insensitively, so every
//! name here is compared lowercased.

use super::parser::Parser;

/// The function a frame scores, as calls can reach it.
pub(super) enum Own {
    /// A named function, by its namespace-qualified name: `app\util\walk`.
    Function {
        qualified: String,
    },
    Method(Method),
    /// A closure assigned to `$variable` that captures it by reference: `$f = function () use (&$f)`.
    Closure {
        variable: Option<String>,
    },
    /// An arrow function: it captures by value, before the assignment that names it.
    Arrow,
}

/// A method: `$this->name()`, `self::`, `static::`, or `Class::name()`; a constructor also through
/// `new Class` or `new self`.
pub(super) struct Method {
    name: String,
    class: String,
    constructor: bool,
}

const MEMBER_ACCESS: &[&str] = &[
    "T_OBJECT_OPERATOR",
    "T_NULLSAFE_OBJECT_OPERATOR",
    "T_DOUBLE_COLON",
];

impl Own {
    pub(super) fn function(namespace: &str, name: &str) -> Own {
        Own::Function {
            qualified: qualify(namespace, name),
        }
    }

    pub(super) fn method(class: &str, name: &str) -> Own {
        Own::Method(Method {
            name: name.to_lowercase(),
            class: class.to_lowercase(),
            constructor: name.eq_ignore_ascii_case("__construct"),
        })
    }
}

fn qualify(namespace: &str, name: &str) -> String {
    let qualified = if namespace.is_empty() {
        name.to_owned()
    } else {
        format!("{namespace}\\{name}")
    };
    qualified.to_lowercase()
}

impl Parser<'_> {
    /// Whether the named call at the cursor (`name(`, `$this->name(`, `Owner::name(`, `new Name(`) calls
    /// the innermost function.
    pub(super) fn calls_itself(&self) -> bool {
        let called = self.text(0).to_lowercase();
        match self.frames.last() {
            Some(Own::Function { qualified }) => self.function_calls_itself(qualified, &called),
            Some(Own::Method(method)) => self.method_calls_itself(method, &called),
            _ => false,
        }
    }

    fn function_calls_itself(&self, qualified: &str, called: &str) -> bool {
        let before = self.before();
        let plain_call =
            !MEMBER_ACCESS.contains(&before) && !matches!(before, "T_FUNCTION" | "T_FN" | "T_NEW");
        plain_call && self.function_name(called).as_deref() == Some(qualified)
    }

    fn method_calls_itself(&self, method: &Method, called: &str) -> bool {
        let owner = match self.i {
            0 | 1 => String::new(),
            i => self.tokens[i - 2].text.to_lowercase(),
        };
        let Method {
            name,
            class,
            constructor,
        } = method;
        match self.before() {
            "T_NEW" => *constructor && (called == "self" || called == class),
            "T_OBJECT_OPERATOR" | "T_NULLSAFE_OBJECT_OPERATOR" => {
                owner == "$this" && called == name
            }
            "T_DOUBLE_COLON" => {
                called == name && ["self", "static", class].contains(&owner.as_str())
            }
            _ => false,
        }
    }

    /// The function a call's name resolves to. ceiling: a qualified name (`Sub\name`) goes through the
    /// file's `use` imports, which are not tracked, so it never matches.
    fn function_name(&self, called: &str) -> Option<String> {
        match self.kind(0) {
            "T_STRING" => Some(qualify(&self.namespace, called)),
            "T_NAME_FULLY_QUALIFIED" => Some(called.trim_start_matches('\\').to_owned()),
            "T_NAME_RELATIVE" => called
                .strip_prefix("namespace\\")
                .map(|name| qualify(&self.namespace, name)),
            _ => None,
        }
    }

    /// `namespace Name;` or `namespace Name {` at the cursor sets the namespace functions are declared in.
    pub(super) fn track_namespace(&mut self) {
        if self.kind(0) != "T_NAMESPACE" {
            return;
        }
        self.namespace = match self.kind(1) {
            "T_STRING" | "T_NAME_QUALIFIED" => self.text(1).to_owned(),
            _ => String::new(),
        };
    }

    /// `$variable(` at the cursor.
    pub(super) fn variable_call(&mut self) {
        if self.variable_calls_itself() {
            self.scorer.recursive_call();
        }
        self.i += 1;
    }

    /// Whether `$variable(` at the cursor calls the innermost closure through the variable it captured.
    fn variable_calls_itself(&self) -> bool {
        let member = MEMBER_ACCESS.contains(&self.before());
        match self.frames.last() {
            Some(Own::Closure {
                variable: Some(variable),
            }) => !member && self.text(0) == variable,
            _ => false,
        }
    }

    /// The variable a closure at the cursor (`function` or `static function`) is assigned to and captures by
    /// reference, if both hold. `use` follows the parameters, which end at `parameters_end`.
    pub(super) fn self_capture(&self, start: usize, parameters_end: usize) -> Option<String> {
        let variable = self.assigned_variable(start)?;
        self.captures_by_reference(parameters_end, variable)
            .then(|| variable.to_owned())
    }

    /// `$variable` in `$variable = [static] function` with `function` at `start`.
    fn assigned_variable(&self, start: usize) -> Option<&str> {
        let before: Vec<_> = self.tokens[..start].iter().rev().take(3).collect();
        let tail = match before.as_slice() {
            [first, rest @ ..] if first.kind == "T_STATIC" => rest,
            all => all,
        };
        match tail {
            [assign, variable, ..] if assign.kind == "=" && variable.kind == "T_VARIABLE" => {
                Some(variable.text)
            }
            _ => None,
        }
    }

    /// Whether `use (...)` right after `parameters_end` lists `&$variable`.
    fn captures_by_reference(&self, parameters_end: usize, variable: &str) -> bool {
        let Some([use_token, open, rest @ ..]) = self.tokens.get(parameters_end + 1..) else {
            return false;
        };
        let captured: Vec<_> = rest.iter().take_while(|token| token.kind != ")").collect();
        let listed = captured
            .windows(2)
            .any(|pair| pair[0].text == "&" && pair[1].text == variable);
        use_token.kind == "T_USE" && open.kind == "(" && listed
    }
}
