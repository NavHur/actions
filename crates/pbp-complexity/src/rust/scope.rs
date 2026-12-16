//! Which function a call names: the local bindings in scope inside each function body, and the forms that
//! reach the function itself.

use syn::ext::IdentExt;
use syn::visit::{self, Visit};
use syn::{Expr, Fields, Item, Pat, PatIdent, UseTree};

/// The function a frame scores, as calls can reach it.
pub enum Own {
    /// A free `fn`. `in_module` when it sits directly in a module, where `self::name` reaches it.
    Function { name: String, in_module: bool },
    /// An `impl` or `trait` method: `self.name`, `Self::name`, or `Owner::name`.
    Method { name: String, owner: String },
    /// A closure: nothing names it.
    Closure,
}

struct Binding {
    name: String,
    /// An immutable `let` whose value is the function itself, so calling it is recursion.
    alias: bool,
}

#[derive(Default)]
struct Block {
    values: Vec<Binding>,
    types: Vec<String>,
}

/// One function body: what it is, and the bindings of each block open inside it, innermost last.
pub struct Frame {
    own: Own,
    blocks: Vec<Block>,
}

impl Frame {
    pub fn new(own: Own) -> Self {
        Frame {
            own,
            blocks: vec![Block::default()],
        }
    }

    pub fn bind_generics(&mut self, generics: &syn::Generics) {
        self.blocks[0].types.extend(
            generics
                .type_params()
                .map(|param| param.ident.unraw().to_string()),
        );
    }

    pub fn open(&mut self) {
        self.blocks.push(Block::default());
    }

    pub fn close(&mut self) {
        self.blocks.pop();
    }

    /// Shadow every name `pat` binds, from here to the end of the innermost block.
    pub fn bind_pattern(&mut self, pat: &Pat) {
        let mut names = PatternNames::default();
        names.visit_pat(pat);
        for name in names.0 {
            self.bind(name, false);
        }
    }

    /// Bind the value-namespace items a block declares, which are in scope across the whole block.
    pub fn bind_items<'a>(&mut self, items: impl Iterator<Item = &'a Item>) {
        for item in items {
            let block = self.blocks.last_mut().expect("open block");
            type_names(item, &mut block.types);
            let mut names = Vec::new();
            item_names(item, &mut names);
            for name in names {
                self.bind(name, false);
            }
        }
    }

    /// `let name = value;`: an alias of the function when the binding is immutable and the value names it.
    pub fn bind_let(&mut self, pat: &Pat, value: Option<&Expr>) {
        let alias = plain_binding(pat).zip(value);
        match alias {
            Some((name, value)) if self.calls_itself(value) => self.bind(name, true),
            _ => self.bind_pattern(pat),
        }
    }

    fn bind(&mut self, name: String, alias: bool) {
        self.blocks
            .last_mut()
            .expect("a frame always has its body's block")
            .values
            .push(Binding { name, alias });
    }

    fn resolves_to_own(&self, name: &str) -> bool {
        let mut innermost_first = self
            .blocks
            .iter()
            .rev()
            .flat_map(|block| block.values.iter().rev());
        let local = innermost_first.find(|binding| binding.name == name);
        match local {
            Some(binding) => binding.alias,
            None => matches!(&self.own, Own::Function { name: own, .. } if own == name),
        }
    }

    /// Whether calling `func` calls this function.
    pub fn calls_itself(&self, func: &Expr) -> bool {
        let Some(segments) = relative_path(func) else {
            return false;
        };
        match (&self.own, segments.as_slice()) {
            (_, [name]) => self.resolves_to_own(name),
            (Own::Function { name, in_module }, [module, called]) => {
                *in_module && module == "self" && called == name
            }
            (Own::Method { name, owner }, [ty, called]) => {
                called == name
                    && (ty == "Self"
                        || ty == owner && !self.blocks.iter().any(|block| block.types.contains(ty)))
            }
            _ => false,
        }
    }

    /// Whether `receiver.method(..)` calls this function.
    pub fn method_calls_itself(&self, receiver: &Expr, method: &str) -> bool {
        let Own::Method { name, .. } = &self.own else {
            return false;
        };
        name == method
            && matches!(transparent(receiver), Expr::Path(path) if path.path.is_ident("self"))
    }
}

/// The segments of a path expression that starts from the current scope: not `::a` or `<T as U>::a`.
fn relative_path(expr: &Expr) -> Option<Vec<String>> {
    let Expr::Path(path) = transparent(expr) else {
        return None;
    };
    let relative = path.qself.is_none() && path.path.leading_colon.is_none();
    let segments = path.path.segments.iter();
    relative.then(|| {
        segments
            .map(|segment| segment.ident.unraw().to_string())
            .collect()
    })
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

fn transparent(expr: &Expr) -> &Expr {
    match expr {
        Expr::Paren(node) => transparent(&node.expr),
        Expr::Cast(node) if matches!(*node.ty, syn::Type::BareFn(_)) => transparent(&node.expr),
        _ => expr,
    }
}

fn type_names(item: &Item, names: &mut Vec<String>) {
    let ident = match item {
        Item::Struct(i) => &i.ident,
        Item::Enum(i) => &i.ident,
        Item::Type(i) => &i.ident,
        Item::Union(i) => &i.ident,
        Item::Trait(i) => &i.ident,
        Item::Mod(i) => &i.ident,
        Item::Use(i) => return use_names(&i.tree, names),
        _ => return,
    };
    names.push(ident.unraw().to_string());
}

fn item_names(item: &Item, names: &mut Vec<String>) {
    match item {
        Item::Fn(item) => names.push(item.sig.ident.unraw().to_string()),
        Item::Const(item) => names.push(item.ident.unraw().to_string()),
        Item::Static(item) => names.push(item.ident.unraw().to_string()),
        Item::Struct(item) if !matches!(item.fields, Fields::Named(_)) => {
            names.push(item.ident.unraw().to_string());
        }
        Item::Use(item) => use_names(&item.tree, names),
        _ => {}
    }
}

fn use_names(tree: &UseTree, names: &mut Vec<String>) {
    match tree {
        UseTree::Path(path) => use_names(&path.tree, names),
        UseTree::Name(name) if name.ident != "self" => names.push(name.ident.unraw().to_string()),
        UseTree::Rename(rename) => names.push(rename.rename.unraw().to_string()),
        UseTree::Group(group) => {
            for tree in &group.items {
                use_names(tree, names);
            }
        }
        UseTree::Name(_) | UseTree::Glob(_) => {}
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
