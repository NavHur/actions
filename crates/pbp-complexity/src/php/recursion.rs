//! PHP folds ASCII case for functions, methods and classes. Receiver and capture variables are case-sensitive.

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

    pub(super) fn method(namespace: &str, class: &str, name: &str) -> Own {
        Own::Method(Method {
            name: name.to_ascii_lowercase(),
            class: qualify(namespace, class),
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
    qualified.to_ascii_lowercase()
}

impl Parser<'_> {
    /// Whether the named call at the cursor (`name(`, `$this->name(`, `Owner::name(`, `new Name(`) calls
    /// the innermost function.
    pub(super) fn calls_itself(&self) -> bool {
        let called = self.text(0).to_ascii_lowercase();
        match self.frames.last() {
            Some(Own::Function { qualified }) => self.function_calls_itself(qualified),
            Some(Own::Method(method)) => self.method_calls_itself(method, &called),
            _ => false,
        }
    }

    fn function_calls_itself(&self, qualified: &str) -> bool {
        let before = self.before();
        let plain_call =
            !MEMBER_ACCESS.contains(&before) && !matches!(before, "T_FUNCTION" | "T_FN" | "T_NEW");
        plain_call && self.symbol_name(self.i).as_deref() == Some(qualified)
    }

    fn method_calls_itself(&self, method: &Method, called: &str) -> bool {
        match self.before() {
            "T_NEW" => {
                method.constructor
                    && self.kind(1) != "T_DOUBLE_COLON"
                    && (called == "self" || self.names_class(self.i, method))
            }
            "T_OBJECT_OPERATOR" | "T_NULLSAFE_OBJECT_OPERATOR" | "T_DOUBLE_COLON" => {
                called == method.name && self.method_owner(method)
            }
            _ => false,
        }
    }

    fn names_class(&self, index: usize, method: &Method) -> bool {
        self.symbol_name(index).as_ref() == Some(&method.class)
    }

    fn method_owner(&self, method: &Method) -> bool {
        let Some(index) = self.i.checked_sub(2) else {
            return false;
        };
        let owner = self.tokens[index].text;
        if self.before() != "T_DOUBLE_COLON" {
            return owner == "$this";
        }
        owner.eq_ignore_ascii_case("self")
            || owner.eq_ignore_ascii_case("static")
            || self.names_class(index, method)
    }

    /// The symbol a name resolves to. ceiling: a qualified name (`Sub\name`) goes through the
    /// file's `use` imports, which are not tracked, so it never matches.
    fn symbol_name(&self, index: usize) -> Option<String> {
        let token = &self.tokens[index];
        let called = token.text.to_ascii_lowercase();
        match token.kind {
            "T_STRING" => Some(qualify(&self.namespace, &called)),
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
    pub(super) fn self_capture(
        &self,
        start: usize,
        parameters_end: usize,
        body_end: usize,
    ) -> Option<String> {
        let variable = self.assigned_variable(start, body_end)?;
        self.captures_by_reference(parameters_end, variable)
            .then(|| variable.to_owned())
    }

    /// `$variable` in `$variable = [static] function` with `function` at `start`.
    fn assigned_variable(&self, start: usize, body_end: usize) -> Option<&str> {
        let (begin, end) = self.closure_span(start, body_end)?;
        let invoked = self
            .tokens
            .get(end + 1)
            .is_some_and(|token| token.kind == "(");
        match &self.tokens[..begin] {
            [.., variable, assign]
                if !invoked && assign.kind == "=" && variable.kind == "T_VARIABLE" =>
            {
                Some(variable.text)
            }
            _ => None,
        }
    }

    fn closure_span(&self, start: usize, mut end: usize) -> Option<(usize, usize)> {
        let mut prefix = &self.tokens[..start];
        while let [rest @ .., last] = prefix {
            match last.kind {
                "T_STATIC" => prefix = rest,
                "(" if self.closer(rest.len(), usize::MAX) == end + 1 => {
                    end += 1;
                    prefix = rest;
                }
                "]" => prefix = &rest[..self.attribute_start(rest.len())?],
                _ => break,
            }
        }
        Some((prefix.len(), end))
    }

    fn attribute_start(&self, end: usize) -> Option<usize> {
        (0..end)
            .rev()
            .find(|&i| self.tokens[i].kind == "T_ATTRIBUTE" && self.closer(i, usize::MAX) == end)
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
