//! Declarations: classes and their members, named functions, closures, arrow functions, and `match`.

use super::parser::{Parser, closer_of};
use super::recursion::Own;

const MODIFIERS: &[&str] = &[
    "T_PUBLIC",
    "T_PROTECTED",
    "T_PRIVATE",
    "T_STATIC",
    "T_ABSTRACT",
    "T_FINAL",
    "T_READONLY",
    "T_VAR",
];

impl<'s> Parser<'s> {
    /// `function name(` rather than a closure's `function (`.
    pub(super) fn named_function_follows(&self) -> bool {
        let offset = if self.text(1) == "&" { 2 } else { 1 };
        !matches!(self.kind(offset), "(" | "EOF")
    }

    pub(super) fn class_declaration(&mut self, name: Option<String>) {
        self.i += 1;
        let name = name.or_else(|| (self.kind(0) == "T_STRING").then(|| self.text(0).to_owned()));
        self.skip_until(&["{"]);
        self.class_body(&name.unwrap_or_else(|| "class@anonymous".to_owned()));
    }

    fn class_body(&mut self, name: &str) {
        let closer = self.closer(self.i, self.tokens.len());
        self.i += 1;
        while self.i < closer && !self.at_end() {
            let before = self.i;
            self.member(name);
            self.advance_if_stalled(before);
        }
        self.i = closer + 1;
    }

    fn member(&mut self, class_name: &str) {
        match self.kind(0) {
            "T_FUNCTION" => self.function_declaration(Some(class_name)),
            "T_ATTRIBUTE" => {
                self.skip_group();
            }
            kind if MODIFIERS.contains(&kind) => self.i += 1,
            "T_USE" => {
                self.skip_until(&[";", "{"]);
                if self.kind(0) == "{" {
                    self.skip_group();
                } else {
                    self.i += 1;
                }
            }
            // Properties, constants, enum cases.
            _ => self.property(class_name),
        }
    }

    /// A property, constant, or enum case, through its `;` or its hooks.
    fn property(&mut self, class_name: &str) {
        let mut variable = "";
        loop {
            match self.kind(0) {
                "EOF" | "}" => return,
                ";" => {
                    self.i += 1;
                    return;
                }
                "{" => return self.property_hooks(class_name, variable),
                _ => self.declarator_token(&mut variable),
            }
        }
    }

    /// The parameter list at the cursor, where a promoted constructor parameter can have hooks.
    fn parameters(&mut self, class_name: &str) {
        let closer = self.closer(self.i, self.tokens.len());
        self.i += 1;
        let mut variable = "";
        while self.i < closer && !self.at_end() {
            match self.kind(0) {
                "{" => self.property_hooks(class_name, variable),
                _ => self.declarator_token(&mut variable),
            }
        }
        self.i = closer + 1;
    }

    /// One step through a property or parameter before its hooks, remembering its `$name`.
    fn declarator_token(&mut self, variable: &mut &'s str) {
        match self.kind(0) {
            // A closure in a default value: its braces are not hooks.
            "T_FUNCTION" => {
                self.skip_until(&["{", ";"]);
                self.skip_group();
            }
            "T_VARIABLE" => {
                *variable = self.text(0);
                self.i += 1;
            }
            kind if closer_of(kind).is_some() => {
                self.skip_group();
            }
            _ => self.i += 1,
        }
    }

    /// `{ get => expression; set(Type $value) { ... } }`: each hook with a body is a function.
    fn property_hooks(&mut self, class_name: &str, variable: &str) {
        let closer = self.closer(self.i, self.tokens.len());
        self.i += 1;
        while self.i < closer && !self.at_end() {
            match self.kind(0) {
                "T_ATTRIBUTE" => {
                    self.skip_group();
                }
                "T_STRING" => self.property_hook(class_name, variable),
                _ => self.i += 1, // `final`, `&`
            }
        }
        self.i = closer + 1;
    }

    /// One hook, named as PHP does: `Class::$property::get`.
    fn property_hook(&mut self, class_name: &str, variable: &str) {
        let line = self.line(self.i);
        let name = format!("{variable}::{}", self.text(0));
        self.skip_until(&["{", "T_DOUBLE_ARROW", ";"]);
        if self.kind(0) == ";" {
            self.i += 1; // an abstract hook
            return;
        }
        let function = self
            .scorer
            .function(format!("{class_name}::{name}"), line, line);
        self.frames
            .push(Own::method(&self.namespace, class_name, &name));
        if self.kind(0) == "{" {
            self.block();
        } else {
            self.i += 1;
            self.expression(&[";"], None);
            self.expect(";");
        }
        self.frames.pop();
        self.scorer.functions[function].end_line = self.line(self.i - 1);
        self.scorer.end_function();
    }

    pub(super) fn function_declaration(&mut self, class_name: Option<&str>) {
        let start = self.i;
        self.i += 1;
        self.expect("&");
        let name = self.text(0).to_owned();
        self.i += 1;
        if self.kind(0) == "(" {
            match class_name {
                Some(class) => self.parameters(class),
                None => {
                    self.skip_group(); // parameters, including nullable types
                }
            }
        }
        self.skip_until(&["{", ";"]);
        if self.kind(0) == ";" {
            // An abstract or interface method.
            self.i += 1;
            return;
        }
        let closer = self.closer(self.i, self.tokens.len() - 1);
        let (qualified, own) = match class_name {
            Some(class) => (
                format!("{class}::{name}"),
                Own::method(&self.namespace, class, &name),
            ),
            None => (name.clone(), Own::function(&self.namespace, &name)),
        };
        self.scorer
            .function(qualified, self.line(start), self.line(closer));
        self.frames.push(own);
        self.block();
        self.frames.pop();
        self.scorer.end_function();
    }

    pub(super) fn closure(&mut self) {
        let start = self.i;
        self.i += 1;
        self.i += usize::from(self.text(0) == "&");
        let parameters_end = (self.kind(0) == "(").then(|| self.skip_group());
        self.skip_until(&["{"]);
        let closer = self.closer(self.i, self.tokens.len() - 1);
        let variable = parameters_end.and_then(|end| self.self_capture(start, end, closer));
        let (line, end_line) = (self.line(start), self.line(closer));
        self.scorer.function("<closure>".to_owned(), line, end_line);
        self.frames.push(Own::Closure { variable });
        self.block();
        self.frames.pop();
        self.scorer.end_function();
    }

    /// `fn (...) => expression`, which ends where the enclosing expression's stop or limit does.
    pub(super) fn arrow_function(&mut self, stop: &[&str], limit: Option<usize>) {
        let start = self.i;
        self.i += 1;
        self.expect("&");
        if self.kind(0) == "(" {
            self.skip_group();
        }
        self.skip_until(&["T_DOUBLE_ARROW"]);
        self.i += 1;
        let line = self.line(start);
        let function = self.scorer.function("<arrow>".to_owned(), line, line);
        self.frames.push(Own::Arrow);
        let mut ends = stop.to_vec();
        ends.extend([",", ")", "]", "}"]);
        self.expression(&ends, limit);
        self.frames.pop();
        let last = self.i.saturating_sub(1).max(start);
        self.scorer.functions[function].end_line = self.line(last);
        self.scorer.end_function();
    }

    pub(super) fn match_expression(&mut self) {
        self.i += 1;
        self.scorer.structural();
        self.condition();
        let closer = self.closer(self.i, self.tokens.len());
        self.i += 1;
        while self.i < closer && !self.at_end() {
            let before = self.i;
            if self.kind(0) == "T_DEFAULT" {
                self.i += 1;
            } else {
                self.match_conditions(closer);
            }
            self.expect("T_DOUBLE_ARROW");
            let region = self.scorer.enter_nesting();
            self.expression(&[","], Some(closer));
            self.scorer.leave_nesting(region);
            self.expect(",");
            self.advance_if_stalled(before);
        }
        self.i = closer + 1;
    }

    /// An arm's comma-separated conditions, each a cyclomatic decision.
    fn match_conditions(&mut self, closer: usize) {
        while self.i < closer {
            self.scorer.decision(1);
            self.expression(&[",", "T_DOUBLE_ARROW"], Some(closer));
            if self.kind(0) != "," {
                break;
            }
            self.i += 1;
        }
    }
}
