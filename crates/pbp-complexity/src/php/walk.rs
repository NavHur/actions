//! The walk over mago's syntax tree that scores a file; php.rs lists the mappings. Nodes without a method
//! here score nothing themselves, and mago's walker carries on to their children.

use mago_span::{HasSpan, Span};
use mago_syntax::cst::cst::{
    AnonymousClass, ArrowFunction, Assignment, AssignmentOperator, AttributeList, Binary,
    BinaryOperator, Break, Class, ClassLikeMember, ClassLikeMemberSelector, Closure, Conditional,
    Continue, DoWhile, Enum, Expression, For, Foreach, Function as FunctionDeclaration,
    FunctionCall, FunctionLikeParameterList, Goto, If, IfBody, IfColonDelimitedBody,
    IfStatementBody, Instantiation, Interface, Literal, Match, MatchArm, Method, MethodBody,
    MethodCall, Namespace, NullSafeMethodCall, Property, PropertyHookBody, PropertyHookList,
    Statement, StaticMethodCall, Switch, SwitchCase, Trait, Try, While,
};
use mago_syntax::cst::{Program, Sequence};
use mago_syntax::walker::{
    MutWalker, walk_assignment_mut, walk_binary_mut, walk_function_call_mut,
    walk_instantiation_mut, walk_method_call_mut, walk_namespace_mut,
    walk_null_safe_method_call_mut, walk_static_method_call_mut,
};

use super::lines;
use super::recursion::{Own, Receiver, self_capture};
use crate::scorer::{Function, Scorer, operator_runs};

/// Score every function in `program`, the tree of `source`.
pub(super) fn score(source: &str, program: &Program) -> Vec<Function> {
    let mut walk = Walk {
        line_starts: lines::starts(source).collect(),
        scorer: Scorer::default(),
        frames: Vec::new(),
        namespace: String::new(),
        class: String::new(),
        class_frames: 0,
    };
    walk.walk_program(program, &mut ());
    walk.scorer.functions
}

struct Walk {
    line_starts: Vec<usize>,
    scorer: Scorer,
    /// The functions being scored, innermost last, as calls can name them.
    frames: Vec<Own>,
    /// The namespace declared last, `App\Util`, or empty for the global one.
    namespace: String,
    /// The class whose members are being walked.
    class: String,
    /// How many of `frames` were open around that class: its `self` is none of those.
    class_frames: usize,
}

/// The text of a name; the source is UTF-8, and mago splits it only at ASCII bytes.
pub(super) fn text(name: &[u8]) -> String {
    String::from_utf8_lossy(name).into_owned()
}

/// `expression` without the grouping parentheses around it.
pub(super) fn ungrouped<'ast, 'arena>(
    mut expression: &'ast Expression<'arena>,
) -> &'ast Expression<'arena> {
    while let Expression::Parenthesized(group) = expression {
        expression = group.expression;
    }
    expression
}

/// The boolean operator of a chain, with `&&` and `and` the same one, as are `||` and `or`.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Boolean {
    And,
    Or,
    Xor,
}

fn boolean(operator: &BinaryOperator) -> Option<Boolean> {
    match operator {
        BinaryOperator::And(_) | BinaryOperator::LowAnd(_) => Some(Boolean::And),
        BinaryOperator::Or(_) | BinaryOperator::LowOr(_) => Some(Boolean::Or),
        BinaryOperator::LowXor(_) => Some(Boolean::Xor),
        _ => None,
    }
}

impl Walk {
    fn line(&self, offset: u32) -> usize {
        self.line_starts
            .partition_point(|&start| start <= offset as usize)
    }

    /// Score the function that `span` covers, from its keyword or name to its last character.
    fn function(&mut self, name: String, span: Span, own: Own, body: impl FnOnce(&mut Self)) {
        let line = self.line(span.start.offset);
        let end_line = self.line(span.end.offset - 1);
        self.scorer.function(name, line, end_line);
        self.frames.push(own);
        body(self);
        self.frames.pop();
        self.scorer.end_function();
    }

    fn nested(&mut self, body: impl FnOnce(&mut Self)) {
        let region = self.scorer.enter_nesting();
        body(self);
        self.scorer.leave_nesting(region);
    }

    /// A loop or `catch`: one structural increment and one decision.
    fn branch(&mut self) {
        self.scorer.structural();
        self.scorer.decision(1);
    }

    // Declarations

    /// Methods, property hooks, and the values of constants and properties. Enum case values are not scored.
    fn members(&mut self, class: String, members: &Sequence<ClassLikeMember>) {
        let enclosing = std::mem::replace(&mut self.class, class);
        let enclosing_frames = std::mem::replace(&mut self.class_frames, self.frames.len());
        for member in members {
            match member {
                ClassLikeMember::Method(method) => self.method(method),
                ClassLikeMember::Constant(constant) => {
                    self.walk_class_like_constant(constant, &mut ());
                }
                ClassLikeMember::Property(Property::Plain(property)) => {
                    self.walk_plain_property(property, &mut ());
                }
                ClassLikeMember::Property(Property::Hooked(property)) => {
                    self.walk_property_item(&property.item, &mut ());
                    self.hooks(property.item.variable().name, &property.hook_list);
                }
                _ => {}
            }
        }
        self.class = enclosing;
        self.class_frames = enclosing_frames;
    }

    fn method(&mut self, method: &Method) {
        self.parameters(&method.parameter_list);
        let MethodBody::Concrete(body) = &method.body else {
            return;
        };
        let name = text(method.name.value);
        let span = method.function.span.join(body.span());
        let own = Own::method(&self.namespace, &self.class, &name);
        let qualified = format!("{}::{name}", self.class);
        self.function(qualified, span, own, |walk| walk.walk_block(body, &mut ()));
    }

    /// Default values, which score in the scope around the function, and the hooks of a constructor's
    /// promoted parameters.
    fn parameters(&mut self, parameters: &FunctionLikeParameterList) {
        for parameter in &parameters.parameters {
            if let Some(default) = &parameter.default_value {
                self.walk_expression(default.value, &mut ());
            }
            if let Some(hooks) = &parameter.hooks {
                self.hooks(parameter.variable.name, hooks);
            }
        }
    }

    /// `{ get => expression; set(Type $value) { ... } }`: each hook with a body is a function, named as
    /// PHP does: `Class::$property::get`.
    fn hooks(&mut self, variable: &[u8], list: &PropertyHookList) {
        for hook in &list.hooks {
            let PropertyHookBody::Concrete(body) = &hook.body else {
                continue;
            };
            let name = format!("{}::{}", text(variable), text(hook.name.value));
            let span = hook.name.span.join(body.span());
            let own = Own::method(&self.namespace, &self.class, &name);
            let qualified = format!("{}::{name}", self.class);
            self.function(qualified, span, own, |walk| {
                walk.walk_property_hook_concrete_body(body, &mut ());
            });
        }
    }

    /// A closure, and the variable it can call itself through.
    fn closure(&mut self, closure: &Closure, variable: Option<String>) {
        self.parameters(&closure.parameter_list);
        let span = closure.function.span.join(closure.body.span());
        let own = Own::Closure { variable };
        self.function("<closure>".to_owned(), span, own, |walk| {
            walk.walk_block(&closure.body, &mut ());
        });
    }

    // Control flow

    /// An `if` or `else if` after its own increment: the condition, the body, and the clauses after it.
    fn if_clauses(&mut self, node: &If) {
        self.scorer.decision(1);
        self.walk_expression(node.condition, &mut ());
        match &node.body {
            IfBody::Statement(body) => self.statement_if_body(body),
            IfBody::ColonDelimited(body) => self.colon_if_body(body),
        }
    }

    fn statement_if_body(&mut self, body: &IfStatementBody) {
        self.nested(|walk| walk.walk_statement(body.statement, &mut ()));
        for clause in &body.else_if_clauses {
            self.else_if(clause.condition, std::slice::from_ref(clause.statement));
        }
        if let Some(clause) = &body.else_clause {
            self.else_clause(clause.statement);
        }
    }

    /// The alternative syntax, `if (...): ... endif;`.
    fn colon_if_body(&mut self, body: &IfColonDelimitedBody) {
        self.nested(|walk| walk.statements(body.statements.as_slice()));
        for clause in &body.else_if_clauses {
            self.else_if(clause.condition, clause.statements.as_slice());
        }
        if let Some(clause) = &body.else_clause {
            self.scorer.fundamental(1);
            self.nested(|walk| walk.statements(clause.statements.as_slice()));
        }
    }

    fn else_if(&mut self, condition: &Expression, body: &[Statement]) {
        self.scorer.fundamental(1);
        self.scorer.decision(1);
        self.walk_expression(condition, &mut ());
        self.nested(|walk| walk.statements(body));
    }

    /// `else`, or the `else if` whose `if` mago nests inside it.
    fn else_clause(&mut self, body: &Statement) {
        self.scorer.fundamental(1);
        match body {
            Statement::If(else_if) => self.if_clauses(else_if),
            _ => self.nested(|walk| walk.walk_statement(body, &mut ())),
        }
    }

    fn statements(&mut self, statements: &[Statement]) {
        for statement in statements {
            self.walk_statement(statement, &mut ());
        }
    }

    /// `break N` and `continue N` past one level are +1 flat, like labeled jumps.
    fn jump(&mut self, level: Option<&Expression>) {
        if let Some(Expression::Literal(Literal::Integer(level))) = level.map(ungrouped)
            && level.value.is_some_and(|levels| levels > 1)
        {
            self.scorer.fundamental(1);
        }
    }

    // Expressions

    /// Walk a boolean chain in source order, collecting its operators.
    fn chain(&mut self, binary: &Binary, operator: Boolean, operators: &mut Vec<Boolean>) {
        self.chain_operand(binary.lhs, operators);
        operators.push(operator);
        self.scorer.decision(1);
        self.chain_operand(binary.rhs, operators);
    }

    /// Grouping parentheses continue the chain; any other operator between two chains keeps them apart.
    fn chain_operand(&mut self, operand: &Expression, operators: &mut Vec<Boolean>) {
        if let Expression::Binary(binary) = ungrouped(operand)
            && let Some(operator) = boolean(&binary.operator)
        {
            self.chain(binary, operator, operators);
        } else {
            self.walk_expression(operand, &mut ());
        }
    }

    /// Count a call when it resolves to the innermost function.
    fn call(&mut self, reaches: impl FnOnce(&Own, &str) -> bool) {
        let itself = self
            .frames
            .last()
            .is_some_and(|own| reaches(own, &self.namespace));
        if itself {
            self.scorer.recursive_call();
        }
    }

    /// Whether `self` and `$this` here name the class of the innermost function.
    fn own_self(&self) -> bool {
        self.frames.len() > self.class_frames
    }

    fn method_call(&mut self, receiver: Receiver, selector: &ClassLikeMemberSelector) {
        let own_self = self.own_self();
        self.call(|own, namespace| own.called_as_method(receiver, selector, namespace, own_self));
    }
}

impl<'ast, 'arena> MutWalker<'ast, 'arena, ()> for Walk {
    fn walk_namespace(&mut self, node: &'ast Namespace<'arena>, context: &mut ()) {
        self.namespace = node
            .name
            .as_ref()
            .map_or_else(String::new, |name| text(name.value()));
        walk_namespace_mut(self, node, context);
    }

    /// Attributes are not scored.
    fn walk_attribute_list(&mut self, _: &'ast AttributeList<'arena>, _: &mut ()) {}

    fn walk_class(&mut self, node: &'ast Class<'arena>, _: &mut ()) {
        self.members(text(node.name.value), &node.members);
    }

    fn walk_interface(&mut self, node: &'ast Interface<'arena>, _: &mut ()) {
        self.members(text(node.name.value), &node.members);
    }

    fn walk_trait(&mut self, node: &'ast Trait<'arena>, _: &mut ()) {
        self.members(text(node.name.value), &node.members);
    }

    fn walk_enum(&mut self, node: &'ast Enum<'arena>, _: &mut ()) {
        self.members(text(node.name.value), &node.members);
    }

    fn walk_anonymous_class(&mut self, node: &'ast AnonymousClass<'arena>, context: &mut ()) {
        if let Some(arguments) = &node.argument_list {
            self.walk_partial_argument_list(arguments, context);
        }
        self.members("class@anonymous".to_owned(), &node.members);
    }

    fn walk_function(&mut self, node: &'ast FunctionDeclaration<'arena>, context: &mut ()) {
        self.parameters(&node.parameter_list);
        let name = text(node.name.value);
        let own = Own::function(&self.namespace, &name);
        let span = node.function.span.join(node.body.span());
        self.function(name, span, own, |walk| walk.walk_block(&node.body, context));
    }

    fn walk_closure(&mut self, node: &'ast Closure<'arena>, _: &mut ()) {
        self.closure(node, None);
    }

    fn walk_arrow_function(&mut self, node: &'ast ArrowFunction<'arena>, context: &mut ()) {
        self.parameters(&node.parameter_list);
        let span = node.r#fn.span.join(node.expression.span());
        self.function("<arrow>".to_owned(), span, Own::Arrow, |walk| {
            walk.walk_expression(node.expression, context);
        });
    }

    fn walk_if(&mut self, node: &'ast If<'arena>, _: &mut ()) {
        self.scorer.structural();
        self.if_clauses(node);
    }

    fn walk_while(&mut self, node: &'ast While<'arena>, context: &mut ()) {
        self.branch();
        self.walk_expression(node.condition, context);
        self.nested(|walk| walk.walk_while_body(&node.body, context));
    }

    fn walk_do_while(&mut self, node: &'ast DoWhile<'arena>, context: &mut ()) {
        self.branch();
        self.nested(|walk| walk.walk_statement(node.statement, context));
        self.walk_expression(node.condition, context);
    }

    fn walk_for(&mut self, node: &'ast For<'arena>, context: &mut ()) {
        self.branch();
        for clause in [&node.initializations, &node.conditions, &node.increments] {
            for expression in clause {
                self.walk_expression(expression, context);
            }
        }
        self.nested(|walk| walk.walk_for_body(&node.body, context));
    }

    fn walk_foreach(&mut self, node: &'ast Foreach<'arena>, context: &mut ()) {
        self.branch();
        self.walk_expression(node.expression, context);
        self.walk_foreach_target(&node.target, context);
        self.nested(|walk| walk.walk_foreach_body(&node.body, context));
    }

    fn walk_switch(&mut self, node: &'ast Switch<'arena>, context: &mut ()) {
        self.scorer.structural();
        self.walk_expression(node.expression, context);
        for case in node.body.cases() {
            if let SwitchCase::Expression(case) = case {
                self.scorer.decision(1);
                self.walk_expression(case.expression, context);
            }
            self.nested(|walk| walk.statements(case.statements()));
        }
    }

    fn walk_try(&mut self, node: &'ast Try<'arena>, context: &mut ()) {
        self.walk_block(&node.block, context);
        for clause in &node.catch_clauses {
            self.branch();
            self.nested(|walk| walk.walk_block(&clause.block, context));
        }
        if let Some(clause) = &node.finally_clause {
            self.walk_block(&clause.block, context);
        }
    }

    fn walk_goto(&mut self, _: &'ast Goto<'arena>, _: &mut ()) {
        self.scorer.fundamental(1);
    }

    fn walk_break(&mut self, node: &'ast Break<'arena>, _: &mut ()) {
        self.jump(node.level);
    }

    fn walk_continue(&mut self, node: &'ast Continue<'arena>, _: &mut ()) {
        self.jump(node.level);
    }

    fn walk_match(&mut self, node: &'ast Match<'arena>, context: &mut ()) {
        self.scorer.structural();
        self.walk_expression(node.expression, context);
        for arm in &node.arms {
            if let MatchArm::Expression(arm) = arm {
                for condition in &arm.conditions {
                    self.scorer.decision(1);
                    self.walk_expression(condition, context);
                }
            }
            self.nested(|walk| walk.walk_expression(arm.expression(), context));
        }
    }

    fn walk_binary(&mut self, node: &'ast Binary<'arena>, context: &mut ()) {
        if let Some(operator) = boolean(&node.operator) {
            let mut operators = Vec::new();
            self.chain(node, operator, &mut operators);
            self.scorer.fundamental(operator_runs(&operators));
            return;
        }
        if node.operator.is_null_coalesce() {
            self.scorer.decision(1);
        }
        walk_binary_mut(self, node, context);
    }

    fn walk_conditional(&mut self, node: &'ast Conditional<'arena>, context: &mut ()) {
        self.scorer.decision(1);
        self.walk_expression(node.condition, context);
        let Some(then) = node.then else {
            return self.walk_expression(node.r#else, context);
        };
        self.scorer.structural();
        self.nested(|walk| {
            walk.walk_expression(then, context);
            walk.walk_expression(node.r#else, context);
        });
    }

    fn walk_assignment(&mut self, node: &'ast Assignment<'arena>, context: &mut ()) {
        if let AssignmentOperator::Coalesce(_) = node.operator {
            self.scorer.decision(1);
        }
        match self_capture(node) {
            Some((closure, variable)) => self.closure(closure, Some(variable)),
            None => walk_assignment_mut(self, node, context),
        }
    }

    fn walk_function_call(&mut self, node: &'ast FunctionCall<'arena>, context: &mut ()) {
        self.call(|own, namespace| own.called_as_function(node.function, namespace));
        walk_function_call_mut(self, node, context);
    }

    fn walk_method_call(&mut self, node: &'ast MethodCall<'arena>, context: &mut ()) {
        self.method_call(Receiver::Object(node.object), &node.method);
        walk_method_call_mut(self, node, context);
    }

    fn walk_null_safe_method_call(
        &mut self,
        node: &'ast NullSafeMethodCall<'arena>,
        context: &mut (),
    ) {
        self.method_call(Receiver::Object(node.object), &node.method);
        walk_null_safe_method_call_mut(self, node, context);
    }

    fn walk_static_method_call(&mut self, node: &'ast StaticMethodCall<'arena>, context: &mut ()) {
        self.method_call(Receiver::Class(node.class), &node.method);
        walk_static_method_call_mut(self, node, context);
    }

    fn walk_instantiation(&mut self, node: &'ast Instantiation<'arena>, context: &mut ()) {
        let own_self = self.own_self();
        self.call(|own, namespace| own.instantiated_by(node.class, namespace, own_self));
        walk_instantiation_mut(self, node, context);
    }
}
