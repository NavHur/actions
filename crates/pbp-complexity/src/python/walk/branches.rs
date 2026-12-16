use super::*;
use std::collections::HashSet;

pub(super) enum IfKind {
    If,
    Elif,
}
impl<'a> Analyzer<'a> {
    fn branch(&mut self, merged: &mut HashSet<String>, walk: impl FnOnce(&mut Self)) {
        let incoming = self.scopes.class_bindings().cloned();
        walk(self);
        if let Some((before, visible)) = incoming.zip(self.scopes.class_bindings()) {
            merged.extend(std::mem::replace(visible, before));
        }
    }

    fn merge(&mut self, merged: HashSet<String>) {
        if let Some(visible) = self.scopes.class_bindings() {
            visible.extend(merged);
        }
    }

    pub(super) fn if_stmt(&mut self, node: &If<'a>, kind: IfKind) {
        match kind {
            IfKind::If => self.scorer.structural(),
            IfKind::Elif => self.scorer.fundamental(1),
        }
        self.scorer.decision(1);
        self.expr(node.test);
        let mut merged = HashSet::new();
        self.branch(&mut merged, |walker| walker.nested_body(node.body));
        match or_else(node.clauses) {
            OrElse::Empty => {}
            OrElse::If(elif) if self.lines.is_elif(elif.start) => self.if_stmt(&elif, IfKind::Elif),
            OrElse::If(inner) => {
                self.scorer.fundamental(1);
                let region = self.scorer.enter_nesting();
                self.if_stmt(&inner, IfKind::If);
                self.scorer.leave_nesting(region);
            }
            OrElse::Body(body) => {
                self.scorer.fundamental(1);
                self.nested_body(body);
            }
        }
        self.merge(merged);
    }

    pub(super) fn if_exp(&mut self, node: &'a ExprIf) {
        self.scorer.structural();
        self.scorer.decision(1);
        self.expr(&node.test);
        let region = self.scorer.enter_nesting();
        let mut merged = HashSet::new();
        self.branch(&mut merged, |walker| walker.expr(&node.body));
        self.expr(&node.orelse);
        self.merge(merged);
        self.scorer.leave_nesting(region);
    }

    pub(super) fn loop_stmt(
        &mut self,
        input: &'a Expr,
        target: Option<&'a Expr>,
        body: &'a [Stmt],
        orelse: &'a [Stmt],
    ) {
        self.scorer.structural();
        self.scorer.decision(1);
        self.expr(input);
        if let Some(target) = target {
            self.expr(target);
            self.scopes.publish_target(target);
        }
        self.nested_body(body);
        if !orelse.is_empty() {
            self.scorer.fundamental(1);
            self.nested_body(orelse);
        }
    }

    pub(super) fn try_stmt(&mut self, node: &'a StmtTry) {
        self.body(&node.body);
        let mut merged = HashSet::new();
        let success = self.scopes.class_bindings().cloned();
        for handler in &node.handlers {
            self.branch(&mut merged, |walker| walker.handler(handler));
            if node.is_star {
                self.merge(merged.clone());
            }
        }
        if let Some((visible, before)) = self.scopes.class_bindings().zip(success) {
            *visible = before;
        }
        self.body(&node.orelse);
        self.merge(merged);
        self.body(&node.finalbody);
    }

    /// Patterns bind class names before guards without scoring expressions.
    pub(super) fn match_stmt(&mut self, node: &'a StmtMatch) {
        self.scorer.structural();
        self.expr(&node.subject);
        let mut merged = HashSet::new();
        for case in &node.cases {
            self.visit_case(case, &mut merged);
        }
        self.merge(merged);
    }

    fn visit_case(&mut self, case: &'a ruff_python_ast::MatchCase, merged: &mut HashSet<String>) {
        self.visit_case_header(case);
        if case.guard.is_none() && irrefutable(&case.pattern) {
            self.scopes.publish_pattern(&case.pattern);
            self.nested_body(&case.body);
        } else {
            self.branch(merged, |walker| {
                if case.guard.is_none() {
                    walker.scopes.publish_pattern(&case.pattern);
                }
                walker.nested_body(&case.body);
            });
        }
    }

    fn handler(&mut self, handler: &'a ExceptHandler) {
        let ExceptHandler::ExceptHandler(handler) = handler;
        self.scorer.structural();
        self.scorer.decision(1);
        self.optional(handler.type_.as_deref());
        if let Some(name) = &handler.name {
            self.scopes.bind_exception(name);
        }
        self.nested_body(&handler.body);
        if let Some(name) = &handler.name {
            self.scopes.clear_exception(name);
        }
    }

    fn visit_case_header(&mut self, case: &'a ruff_python_ast::MatchCase) {
        let capture =
            matches!(&case.pattern, Pattern::MatchAs(capture) if capture.pattern.is_none());
        if !capture || case.guard.is_some() {
            self.scorer.decision(1);
        }
        if let Some(guard) = &case.guard {
            self.scopes.publish_pattern(&case.pattern);
            self.scorer.fundamental(1);
            self.scorer.decision(1);
            self.expr(guard);
        }
    }
}

fn irrefutable(pattern: &Pattern) -> bool {
    match pattern {
        Pattern::MatchAs(node) => node.pattern.as_deref().is_none_or(irrefutable),
        Pattern::MatchOr(node) => node.patterns.iter().any(irrefutable),
        _ => false,
    }
}

fn or_else(clauses: &[ElifElseClause]) -> OrElse<'_> {
    let Some((first, rest)) = clauses.split_first() else {
        return OrElse::Empty;
    };
    if let Some(test) = &first.test {
        return OrElse::If(If {
            start: first.start(),
            test,
            body: &first.body,
            clauses: rest,
        });
    }
    match &first.body[..] {
        [Stmt::If(node)] => OrElse::If(If {
            start: node.start(),
            test: &node.test,
            body: &node.body,
            clauses: &node.elif_else_clauses,
        }),
        body => OrElse::Body(body),
    }
}
