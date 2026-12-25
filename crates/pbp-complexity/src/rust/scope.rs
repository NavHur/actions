//! Which function a call names: the bindings each function body has opened so far, over the file's items.

mod imports;
mod items;
mod resolve;
mod table;

use syn::ext::IdentExt;
use syn::visit::{self, Visit};
use syn::{Expr, Generics, Pat, PatIdent};

use items::segments;
pub use items::type_path;
use table::{Def, Namespace, Root};
pub use table::{ScopeId, Table};

/// An `impl` or `trait`: what `Self` stands for in it, and the type parameters it declares.
pub struct Owner {
    def: Def,
    parameters: Vec<String>,
}

impl Owner {
    /// The owner whose self type is written as `path` in `scope`; `None` for a type no path names (`&T`).
    pub fn new(
        names: &Table,
        scope: ScopeId,
        path: Option<&[String]>,
        generics: &Generics,
    ) -> Self {
        let parameters = type_parameters(generics);
        let def = match path {
            Some([name]) if parameters.contains(name) => Some(Def::item(Root::TypeParameter, name)),
            Some(path) => names.resolve(scope, path, Namespace::Types),
            None => None,
        };
        let def = def.unwrap_or_else(foreign_self);
        Owner { def, parameters }
    }

    /// In a trait `impl` for a type the file doesn't define, only `Self` names the type: `Type::name` there
    /// is the type's own method (`str::len`), which the `impl` forwards to. An inherent `impl` needs no such
    /// care, since `Type::name` is the method itself wherever in the crate the type is declared.
    pub fn implement_trait(&mut self) {
        if !is_defined_here(&self.def) {
            self.def = foreign_self();
        }
    }
}

fn foreign_self() -> Def {
    Def::Item {
        root: Root::ForeignSelf,
        path: Vec::new(),
    }
}

/// Whether the paths show the type as declared in the file.
fn is_defined_here(def: &Def) -> bool {
    matches!(def, Def::Item { root: Root::Scope(_) | Root::TypeParameter, path } if path.len() == 1)
}

fn type_parameters(generics: &Generics) -> Vec<String> {
    let parameters = generics.type_params();
    parameters
        .map(|parameter| parameter.ident.unraw().to_string())
        .collect()
}

/// The function a frame scores, as calls can reach it.
struct Own {
    def: Def,
    /// The method's name, which `self.name` reaches.
    method: Option<String>,
}

/// A parameter, `let`, pattern, or type parameter, and what it stands for when that is known.
struct Binding {
    name: String,
    namespace: Namespace,
    def: Option<Def>,
}

/// One block or pattern scope. Its bindings shadow the items its block declares.
#[derive(Default)]
struct Rib {
    items: Option<ScopeId>,
    bindings: Vec<Binding>,
}

/// One function body: what it is, and the ribs open inside it, innermost last.
pub struct Frame {
    /// `None` for a closure: nothing names it.
    own: Option<Own>,
    /// The scope the function is declared in.
    outer: ScopeId,
    ribs: Vec<Rib>,
}

impl Frame {
    fn new(own: Option<Own>, outer: ScopeId) -> Self {
        let ribs = vec![Rib::default()];
        Frame { own, outer, ribs }
    }

    pub fn closure(scope: ScopeId) -> Self {
        Self::new(None, scope)
    }

    pub fn function(name: &str, scope: ScopeId) -> Self {
        let def = Def::item(Root::Scope(scope), name);
        Self::new(Some(Own { def, method: None }), scope)
    }

    pub fn method(name: &str, owner: &Owner, names: &Table, scope: ScopeId) -> Self {
        let method = name.to_owned();
        let def = names.descend(
            owner.def.clone(),
            std::slice::from_ref(&method),
            Namespace::Values,
        );
        let own = def.map(|def| Own {
            def,
            method: Some(method),
        });
        let mut frame = Self::new(own, scope);
        frame.bind("Self".to_owned(), Namespace::Types, Some(owner.def.clone()));
        frame.bind_type_parameters(&owner.parameters);
        frame
    }

    pub fn bind_generics(&mut self, generics: &Generics) {
        self.bind_type_parameters(&type_parameters(generics));
    }

    fn bind_type_parameters(&mut self, parameters: &[String]) {
        for name in parameters {
            let def = Def::item(Root::TypeParameter, name);
            self.bind(name.clone(), Namespace::Types, Some(def));
        }
    }

    pub fn open(&mut self) {
        self.ribs.push(Rib::default());
    }

    pub fn close(&mut self) {
        self.ribs.pop();
    }

    /// Bring the items of the block just opened into scope, across the whole block.
    pub fn bind_items(&mut self, block: ScopeId) {
        self.innermost().items = Some(block);
    }

    fn innermost(&mut self) -> &mut Rib {
        let rib = self.ribs.last_mut();
        rib.expect("a frame always has its body's rib")
    }

    fn bind(&mut self, name: String, namespace: Namespace, def: Option<Def>) {
        self.innermost().bindings.push(Binding {
            name,
            namespace,
            def,
        });
    }

    /// Shadow every name `pat` binds, from here to the end of the innermost block.
    pub fn bind_pattern(&mut self, pat: &Pat) {
        let mut names = PatternNames::default();
        names.visit_pat(pat);
        for name in names.0 {
            self.bind(name, Namespace::Values, None);
        }
    }

    /// `let name = value;`: an alias of what the value names, when the binding is immutable.
    pub fn bind_let(&mut self, names: &Table, pat: &Pat, value: Option<&Expr>) {
        match plain_binding(pat).zip(value) {
            Some((name, value)) => {
                let def = self.named_by(names, value);
                self.bind(name, Namespace::Values, def);
            }
            None => self.bind_pattern(pat),
        }
    }

    /// Whether calling `func` calls this function.
    pub fn calls_itself(&self, names: &Table, func: &Expr) -> bool {
        let own = self.own.as_ref();
        own.is_some_and(|own| self.named_by(names, func).as_ref() == Some(&own.def))
    }

    /// Whether `receiver.method(..)` calls this function.
    pub fn method_calls_itself(&self, names: &Table, receiver: &Expr, method: &str) -> bool {
        let own = self.own.as_ref().and_then(|own| own.method.as_deref());
        own == Some(method)
            && matches!(self.transparent(names, receiver), Expr::Path(path) if path.path.is_ident("self"))
    }

    /// What the value `expr` names, when it is a path.
    fn named_by(&self, names: &Table, expr: &Expr) -> Option<Def> {
        match self.transparent(names, expr) {
            Expr::Path(path) if path.qself.is_none() => {
                self.resolve(names, &segments(&path.path), Namespace::Values)
            }
            _ => None,
        }
    }

    fn resolve(&self, names: &Table, path: &[String], namespace: Namespace) -> Option<Def> {
        let (first, rest) = path.split_first()?;
        match self.local(names, first, namespace.of_first(rest)) {
            Some(binding) => names.descend(binding.def.clone()?, rest, namespace),
            None => names.resolve(self.scope(), path, namespace),
        }
    }

    fn scope(&self) -> ScopeId {
        let mut innermost_first = self.ribs.iter().rev();
        innermost_first
            .find_map(|rib| rib.items)
            .unwrap_or(self.outer)
    }

    /// The binding `name` reaches, or `None` when a nearer block's item, or nothing here, has that name.
    fn local(&self, names: &Table, name: &str, namespace: Namespace) -> Option<&Binding> {
        for rib in self.ribs.iter().rev() {
            let mut latest_first = rib.bindings.iter().rev();
            let found = latest_first.find(|b| b.namespace == namespace && b.name == name);
            let items = rib.items;
            if found.is_some() || items.is_some_and(|items| names.binds(items, name, namespace)) {
                return found;
            }
        }
        None
    }

    /// `expr` without its parentheses and its casts to a function pointer.
    fn transparent<'a>(&self, names: &Table, expr: &'a Expr) -> &'a Expr {
        match expr {
            Expr::Paren(node) => self.transparent(names, &node.expr),
            Expr::Cast(node) if self.is_fn_pointer(names, &node.ty) => {
                self.transparent(names, &node.expr)
            }
            _ => expr,
        }
    }

    fn is_fn_pointer(&self, names: &Table, ty: &syn::Type) -> bool {
        let named = || self.resolve(names, &type_path(ty)?, Namespace::Types);
        matches!(ty, syn::Type::BareFn(_)) || named() == Some(Def::FnPointer)
    }
}

/// `name` or `name: Type`, bound neither `mut` nor `ref`.
fn plain_binding(pat: &Pat) -> Option<String> {
    match pat {
        Pat::Type(typed) => plain_binding(&typed.pat),
        Pat::Ident(PatIdent {
            by_ref: None,
            mutability: None,
            subpat: None,
            ident,
            ..
        }) => Some(ident.unraw().to_string()),
        _ => None,
    }
}

/// The names a pattern binds.
#[derive(Default)]
struct PatternNames(Vec<String>);

impl<'ast> Visit<'ast> for PatternNames {
    fn visit_pat_ident(&mut self, node: &'ast PatIdent) {
        self.0.push(node.ident.unraw().to_string());
        visit::visit_pat_ident(self, node);
    }

    /// Constants and ranges inside a pattern bind nothing.
    fn visit_expr(&mut self, _: &'ast Expr) {}
}
