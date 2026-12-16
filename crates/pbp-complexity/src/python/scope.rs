//! Python's name resolution, enough to tell which binding a call's name reaches: a name bound anywhere in a
//! function is local to all of it unless declared `global` or `nonlocal`, comprehensions have their own
//! scope, and code in a function never sees the scope of a class around it.

use std::collections::HashSet;

use ruff_python_ast::visitor::{self, Visitor};
use ruff_python_ast::{
    Alias, Comprehension, ExceptHandler, Expr, ExprContext, ExprDictComp, ExprName, ExprNamed,
    Parameters, Pattern, Stmt, StmtClassDef, StmtFunctionDef,
};

enum Kind {
    Module,
    TypeParameters,
    Function,
    Class(Names),
    Comprehension,
}

pub struct Scope {
    kind: Kind,
    locals: HashSet<String>,
    globals: HashSet<String>,
    nonlocals: HashSet<String>,
}

/// The scope that binds a name: an index into `Scopes`, valid while that scope is open.
pub type Binding = usize;

#[derive(Clone)]
pub struct BoundName {
    pub name: String,
    pub binding: Binding,
}

impl Scope {
    pub fn type_parameters(params: &ruff_python_ast::TypeParams) -> Self {
        let mut names = Names::default();
        for param in params.iter() {
            names.bind(param.name());
        }
        Scope::new(Kind::TypeParameters, names)
    }

    fn new(kind: Kind, names: Names) -> Self {
        Scope {
            kind,
            locals: names.locals,
            globals: names.globals,
            nonlocals: names.nonlocals,
        }
    }

    /// A function's scope; `receiver` is its first parameter's name when it is a method that never rebinds it.
    pub fn function(function: &StmtFunctionDef) -> (Self, Option<String>) {
        let mut names = Names::default();
        names.visit_body(&function.body);
        let receiver = first_parameter(&function.parameters)
            .filter(|first| !names.locals.contains(first) && !is_static(function));
        names.parameters(&function.parameters);
        (Scope::new(Kind::Function, names), receiver)
    }

    pub fn lambda(parameters: Option<&Parameters>, body: &Expr) -> Self {
        let mut names = Names::default();
        names.visit_expr(body);
        if let Some(parameters) = parameters {
            names.parameters(parameters);
        }
        Scope::new(Kind::Function, names)
    }

    pub fn class(body: &[Stmt]) -> Self {
        let mut names = Names::default();
        names.visit_body(body);
        Scope::new(Kind::Class(Names::default()), names)
    }

    /// The scope of a comprehension: the names its `for` clauses bind.
    pub fn comprehension(generators: &[Comprehension]) -> Self {
        let mut names = Names::default();
        for generator in generators {
            names.visit_expr(&generator.target);
        }
        Scope::new(Kind::Comprehension, names)
    }

    pub fn is_class(&self) -> bool {
        matches!(self.kind, Kind::Class(_))
    }

    /// The binding `name` reaches here, at `index`, if this scope decides it.
    fn binding(&self, name: &str, index: Binding) -> Option<Binding> {
        if self.globals.contains(name) {
            return Some(0);
        }
        let local = self.locals.contains(name) && !self.nonlocals.contains(name);
        local.then_some(index)
    }
}

fn first_parameter(parameters: &Parameters) -> Option<String> {
    let first = parameters
        .posonlyargs
        .iter()
        .chain(&parameters.args)
        .next()?;
    Some(first.parameter.name.to_string())
}

fn is_static(function: &StmtFunctionDef) -> bool {
    function
        .decorator_list
        .iter()
        .any(|decorator| match &decorator.expression {
            Expr::Name(name) => name.id.as_str() == "staticmethod",
            Expr::Attribute(attribute) => attribute.attr.as_str() == "staticmethod",
            _ => false,
        })
}

/// The scopes open at the walk's position, the module's first.
pub struct Scopes(Vec<Scope>);

impl Scopes {
    fn class_values(&mut self) -> Option<&mut Names> {
        match &mut self.0.last_mut()?.kind {
            Kind::Class(values) => Some(values),
            _ => None,
        }
    }

    pub fn class_bindings(&mut self) -> Option<&mut HashSet<String>> {
        Some(&mut self.class_values()?.locals)
    }

    pub fn finish_statement(&mut self, statement: &Stmt) {
        let Some(values) = self.class_values() else {
            return;
        };
        match statement {
            Stmt::For(_)
            | Stmt::While(_)
            | Stmt::If(_)
            | Stmt::With(_)
            | Stmt::Match(_)
            | Stmt::Try(_) => {}
            Stmt::AnnAssign(node) if node.value.is_none() => {}
            Stmt::Delete(_) | Stmt::Assign(_) => {}
            _ => values.visit_stmt(statement),
        }
    }

    pub fn delete_target(&mut self, target: &Expr) {
        if let Some(values) = self.class_values() {
            let mut deleted = Names::default();
            deleted.visit_expr(target);
            values.locals.retain(|name| !deleted.locals.contains(name));
        }
    }

    pub fn publish_target(&mut self, target: &Expr) {
        if let Some(values) = self.class_values() {
            values.visit_expr(target);
        }
    }

    pub fn publish_pattern(&mut self, pattern: &Pattern) {
        if let Some(values) = self.class_values() {
            values.visit_pattern(pattern);
        }
    }

    pub fn bind_exception(&mut self, name: &str) {
        if let Some(values) = self.class_values() {
            values.bind(name);
        }
    }

    pub fn clear_exception(&mut self, name: &str) {
        if let Some(values) = self.class_values() {
            values.locals.remove(name);
        }
    }

    pub fn bound_name(&self, name: &str) -> BoundName {
        BoundName {
            name: name.to_owned(),
            binding: self
                .innermost()
                .binding(name, self.0.len() - 1)
                .unwrap_or_else(|| self.resolve(name)),
        }
    }

    pub fn new() -> Self {
        Scopes(vec![Scope::new(Kind::Module, Names::default())])
    }

    pub fn push(&mut self, scope: Scope) -> Binding {
        self.0.push(scope);
        self.0.len() - 1
    }

    pub fn pop(&mut self) -> Scope {
        assert!(self.0.len() > 1, "the module scope stays open");
        self.0.pop().expect("an open scope")
    }

    pub fn innermost(&self) -> &Scope {
        self.0.last().expect("the module scope stays open")
    }

    /// The scope whose binding `name` reaches from the innermost scope; the module's for globals and builtins.
    pub fn resolve(&self, name: &str) -> Binding {
        let innermost = self.0.len() - 1;
        let annotation = matches!(self.innermost().kind, Kind::TypeParameters);
        if annotation && let Some(binding) = self.innermost().binding(name, innermost) {
            return binding;
        }
        let innermost = innermost - usize::from(annotation);
        let current = &self.0[innermost];
        // A pending class local falls back to the module, skipping enclosing functions.
        if let Kind::Class(visible) = &current.kind
            && current.binding(name, innermost) == Some(innermost)
            && !visible.locals.contains(name)
        {
            return 0;
        }
        self.0
            .iter()
            .enumerate()
            .rev()
            .filter(|(index, scope)| *index == innermost || !scope.is_class())
            .find_map(|(index, scope)| scope.binding(name, index))
            .unwrap_or(0)
    }
}

/// The names a scope binds, from its body without descending into the scopes nested in it.
#[derive(Default)]
struct Names {
    locals: HashSet<String>,
    globals: HashSet<String>,
    nonlocals: HashSet<String>,
    /// Inside a comprehension, whose targets are its own but whose `:=` targets are ours.
    comprehensions: usize,
}

enum ImportKind {
    Import,
    From,
}

impl Names {
    fn bind(&mut self, name: &str) {
        self.locals.insert(name.to_owned());
    }

    fn parameters(&mut self, parameters: &Parameters) {
        for parameter in parameters.iter() {
            self.bind(parameter.name());
        }
    }

    fn comprehension(&mut self, elements: &[&Expr], generators: &[Comprehension]) {
        let Some((first, rest)) = generators.split_first() else {
            return;
        };
        // The first iterable is evaluated in the enclosing scope.
        self.visit_expr(&first.iter);
        self.comprehensions += 1;
        for element in elements {
            self.visit_expr(element);
        }
        self.clause(first);
        for generator in rest {
            self.visit_expr(&generator.iter);
            self.clause(generator);
        }
        self.comprehensions -= 1;
    }

    fn clause(&mut self, generator: &Comprehension) {
        self.visit_expr(&generator.target);
        for condition in &generator.ifs {
            self.visit_expr(condition);
        }
    }

    fn function_header(&mut self, function: &StmtFunctionDef) {
        self.bind(&function.name);
        for decorator in &function.decorator_list {
            self.visit_expr(&decorator.expression);
        }
        self.defaults(&function.parameters);
    }

    fn class_header(&mut self, class: &StmtClassDef) {
        self.bind(&class.name);
        for decorator in &class.decorator_list {
            self.visit_expr(&decorator.expression);
        }
        if let Some(arguments) = &class.arguments {
            self.visit_arguments(arguments);
        }
    }

    /// Parameter defaults are evaluated in the scope that defines the function.
    fn defaults(&mut self, parameters: &Parameters) {
        let defaults = parameters
            .iter_non_variadic_params()
            .filter_map(|parameter| parameter.default());
        for default in defaults {
            self.visit_expr(default);
        }
    }

    /// `import a.b` binds `a`; `as` binds its name; `from m import *` binds nothing we can see.
    fn imports(&mut self, names: &[Alias], kind: ImportKind) {
        for alias in names {
            let bound = match &alias.asname {
                Some(asname) => asname.as_str(),
                None if matches!(kind, ImportKind::Import) => {
                    alias.name.split('.').next().unwrap_or_default()
                }
                None => alias.name.as_str(),
            };
            if bound != "*" {
                self.bind(bound);
            }
        }
    }

    fn name(&mut self, name: &ExprName) {
        let binds = matches!(name.ctx, ExprContext::Store | ExprContext::Del);
        if binds && self.comprehensions == 0 {
            self.bind(&name.id);
        }
    }

    /// `target := value` binds in the enclosing function even inside a comprehension.
    fn walrus(&mut self, named: &ExprNamed) {
        if let Expr::Name(target) = &*named.target {
            self.bind(&target.id);
        }
        self.visit_expr(&named.value);
    }

    fn dict_comprehension(&mut self, node: &ExprDictComp) {
        let key = node.key.as_deref();
        let elements: Vec<&Expr> = key.into_iter().chain([&*node.value]).collect();
        self.comprehension(&elements, &node.generators);
    }
}

impl<'a> Visitor<'a> for Names {
    fn visit_stmt(&mut self, stmt: &'a Stmt) {
        match stmt {
            Stmt::FunctionDef(function) => self.function_header(function),
            Stmt::ClassDef(class) => self.class_header(class),
            Stmt::Global(global) => self
                .globals
                .extend(global.names.iter().map(ToString::to_string)),
            Stmt::Nonlocal(nonlocal) => {
                self.nonlocals
                    .extend(nonlocal.names.iter().map(ToString::to_string));
            }
            Stmt::Import(import) => self.imports(&import.names, ImportKind::Import),
            Stmt::ImportFrom(import) => self.imports(&import.names, ImportKind::From),
            _ => visitor::walk_stmt(self, stmt),
        }
    }

    fn visit_expr(&mut self, expr: &'a Expr) {
        match expr {
            Expr::Name(name) => self.name(name),
            Expr::Named(named) => self.walrus(named),
            Expr::Lambda(lambda) => {
                if let Some(parameters) = &lambda.parameters {
                    self.defaults(parameters);
                }
            }
            Expr::ListComp(node) => self.comprehension(&[&node.elt], &node.generators),
            Expr::SetComp(node) => self.comprehension(&[&node.elt], &node.generators),
            Expr::Generator(node) => self.comprehension(&[&node.elt], &node.generators),
            Expr::DictComp(node) => self.dict_comprehension(node),
            _ => visitor::walk_expr(self, expr),
        }
    }

    fn visit_except_handler(&mut self, handler: &'a ExceptHandler) {
        let ExceptHandler::ExceptHandler(inner) = handler;
        if let Some(name) = &inner.name {
            self.bind(name);
        }
        visitor::walk_except_handler(self, handler);
    }

    fn visit_pattern(&mut self, pattern: &'a Pattern) {
        let bound = match pattern {
            Pattern::MatchAs(node) => node.name.as_ref(),
            Pattern::MatchStar(node) => node.name.as_ref(),
            Pattern::MatchMapping(node) => node.rest.as_ref(),
            _ => None,
        };
        if let Some(name) = bound {
            self.bind(name);
        }
        visitor::walk_pattern(self, pattern);
    }
}
