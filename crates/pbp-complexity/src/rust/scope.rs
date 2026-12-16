//! Which function a call names: the local bindings in scope inside each function body, and the forms that
//! reach the function itself.

use std::collections::HashMap;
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
    types: HashMap<String, LocalType>,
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
                .map(|param| (param.ident.unraw().to_string(), LocalType::Other)),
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
    pub fn bind_items<'a>(&mut self, file: &FileItems, items: impl Iterator<Item = &'a Item>) {
        for item in items {
            let block = self.blocks.last_mut().expect("open block");
            let mut names = Vec::new();
            if let Item::Use(i) = item {
                file.bind_imports(i, &self.own, &mut block.types, &mut names);
            } else {
                file.bind_type(item, &self.own, &mut block.types);
                item_names(item, &mut names);
            }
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
        let Some(segments) = relative_path(self.transparent(func)) else {
            return false;
        };
        match (&self.own, segments.as_slice()) {
            (_, [name]) => self.resolves_to_own(name),
            (Own::Function { name, in_module }, [module, called]) => {
                *in_module && module == "self" && called == name
            }
            (Own::Method { name, owner }, [ty, called]) => {
                called == name && (ty == "Self" || self.is_owner(ty, owner))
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
            && matches!(self.transparent(receiver), Expr::Path(path) if path.path.is_ident("self"))
    }
}

/// The segments of a path expression that starts from the current scope: not `::a` or `<T as U>::a`.
fn relative_path(expr: &Expr) -> Option<Vec<String>> {
    let Expr::Path(path) = expr else {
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

impl Frame {
    fn local_type(&self, name: &str) -> Option<&LocalType> {
        self.blocks
            .iter()
            .rev()
            .find_map(|block| block.types.get(name))
    }

    fn is_owner(&self, ty: &str, owner: &str) -> bool {
        self.local_type(ty)
            .map_or(ty == owner, |kind| matches!(kind, LocalType::Owner))
    }

    fn function_pointer(&self, ty: &syn::Type) -> bool {
        match ty {
            syn::Type::BareFn(_) => true,
            syn::Type::Path(path) if path.qself.is_none() => {
                path.path.get_ident().is_some_and(|id| {
                    matches!(
                        self.local_type(&id.unraw().to_string()),
                        Some(LocalType::Pointer)
                    )
                })
            }
            _ => false,
        }
    }

    fn transparent<'a>(&self, expr: &'a Expr) -> &'a Expr {
        match expr {
            Expr::Paren(node) => self.transparent(&node.expr),
            Expr::Cast(node) if self.function_pointer(&node.ty) => self.transparent(&node.expr),
            _ => expr,
        }
    }
}

enum LocalType {
    Owner,
    Pointer,
    Other,
}

#[derive(Default)]
pub struct FileItems {
    pub module: Vec<String>,
    declarations: HashMap<Vec<String>, bool>,
}

fn type_ident(item: &Item) -> Option<&syn::Ident> {
    Some(match item {
        Item::Struct(i) => &i.ident,
        Item::Enum(i) => &i.ident,
        Item::Type(i) => &i.ident,
        Item::Union(i) => &i.ident,
        Item::Trait(i) => &i.ident,
        Item::Mod(i) => &i.ident,
        _ => return None,
    })
}

impl FileItems {
    pub fn new(items: &[Item]) -> Self {
        let mut file = Self::default();
        file.index(items);
        file
    }

    fn index(&mut self, items: &[Item]) {
        for item in items {
            self.declare(item);
            if let Item::Mod(m) = item
                && let Some((_, body)) = &m.content
            {
                self.module.push(m.ident.unraw().to_string());
                self.index(body);
                self.module.pop();
            }
        }
    }

    fn declare(&mut self, item: &Item) {
        let (id, is_type) = match item {
            Item::Fn(i) => (&i.sig.ident, false),
            Item::Const(i) => (&i.ident, false),
            Item::Static(i) => (&i.ident, false),
            _ => {
                let Some(id) = type_ident(item) else { return };
                (id, true)
            }
        };
        let mut path = self.module.clone();
        path.push(id.unraw().to_string());
        *self.declarations.entry(path).or_default() |= is_type;
    }

    fn target(&self, path: &[String], own: &Own) -> Option<LocalType> {
        let (root, rest) = path.split_first()?;
        let full = match root.as_str() {
            "crate" => rest.to_vec(),
            "self" => [self.module.as_slice(), rest].concat(),
            _ => return Some(LocalType::Other),
        };
        match self.declarations.get(&full) {
            Some(false) => None,
            Some(true) if self.owner_path(&full, own) => Some(LocalType::Owner),
            _ => Some(LocalType::Other),
        }
    }

    fn owner_path(&self, path: &[String], own: &Own) -> bool {
        matches!((path.split_last(),own),(Some((name,module)),Own::Method{owner,..}) if name==owner && module==self.module)
    }

    fn alias(&self, ty: &syn::Type, own: &Own) -> LocalType {
        match ty {
            syn::Type::BareFn(_) => LocalType::Pointer,
            syn::Type::Path(p) if p.qself.is_none() && p.path.leading_colon.is_none() => {
                let path: Vec<_> = p
                    .path
                    .segments
                    .iter()
                    .map(|s| s.ident.unraw().to_string())
                    .collect();
                self.target(&path, own).unwrap_or(LocalType::Other)
            }
            _ => LocalType::Other,
        }
    }

    fn bind_imports(
        &self,
        i: &syn::ItemUse,
        own: &Own,
        types: &mut HashMap<String, LocalType>,
        names: &mut Vec<String>,
    ) {
        imports(&i.tree, &mut vec![], &mut |path, name| {
            if let Some(kind) = self.target(path, own) {
                types.insert(name.clone(), kind);
            }
            names.push(name);
        });
    }

    fn bind_type(&self, item: &Item, own: &Own, types: &mut HashMap<String, LocalType>) {
        if let Some(id) = type_ident(item) {
            let kind = match item {
                Item::Type(i) => self.alias(&i.ty, own),
                _ => LocalType::Other,
            };
            types.insert(id.unraw().to_string(), kind);
        }
    }
}

fn item_names(item: &Item, names: &mut Vec<String>) {
    match item {
        Item::Fn(item) => names.push(item.sig.ident.unraw().to_string()),
        Item::Const(item) => names.push(item.ident.unraw().to_string()),
        Item::Static(item) => names.push(item.ident.unraw().to_string()),
        Item::Struct(item) if !matches!(item.fields, Fields::Named(_)) => {
            names.push(item.ident.unraw().to_string());
        }
        _ => {}
    }
}

fn imports(tree: &UseTree, path: &mut Vec<String>, bind: &mut impl FnMut(&[String], String)) {
    match tree {
        UseTree::Path(p) => {
            path.push(p.ident.unraw().to_string());
            imports(&p.tree, path, bind);
            path.pop();
        }
        UseTree::Group(g) => {
            for child in &g.items {
                imports(child, path, bind)
            }
        }
        UseTree::Name(n) if n.ident != "self" => bind_leaf(path, &n.ident, &n.ident, bind),
        UseTree::Rename(r) => bind_leaf(path, &r.ident, &r.rename, bind),
        _ => {}
    }
}

fn bind_leaf(
    path: &mut Vec<String>,
    id: &syn::Ident,
    name: &syn::Ident,
    bind: &mut impl FnMut(&[String], String),
) {
    path.push(id.unraw().to_string());
    bind(path, name.unraw().to_string());
    path.pop();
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
