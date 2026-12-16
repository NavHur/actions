//! Which function a call names: the local bindings in scope inside each function body, and the forms that
//! reach the function itself.

use std::collections::{HashMap, HashSet};
use syn::ext::IdentExt;
use syn::visit::{self, Visit};
use syn::{Expr, Fields, Item, Pat, PatIdent, UseTree};

/// The function a frame scores, as calls can reach it.
pub enum Own {
    /// A free `fn`. `in_module` when it sits directly in a module, where `self::name` reaches it.
    Function { name: String, in_module: bool },
    /// An `impl` or `trait` method: `self.name`, `Self::name`, or `Owner::name`.
    Method { name: String, path: Vec<String> },
    /// A closure: nothing names it.
    Closure,
}

struct Binding {
    name: String,
    /// Whether this binding names the current function.
    alias: bool,
}

#[derive(Default)]
struct Block {
    imported_types: HashMap<String, LocalType>,
    imported_values: HashMap<String, bool>,
    values: Vec<Binding>,
    types: HashMap<String, LocalType>,
}

/// One function body: what it is, and the bindings of each block open inside it, innermost last.
pub struct Frame {
    own: Own,
    blocks: Vec<Block>,
}

impl Frame {
    pub fn new(own: Own, file: &FileItems) -> Self {
        let mut outer = Block::default();
        if let Own::Method { path, .. } = &own {
            for name in file.owner_names(path) {
                outer.types.insert(name, LocalType::Owner);
            }
        }
        Frame {
            own,
            blocks: vec![outer],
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
        let mut aliases = Vec::new();
        let mut pending = Vec::new();
        for item in items {
            if let Item::Use(i) = item {
                imports(&i.tree, &mut vec![], &mut |path, name| {
                    pending.push((name, path.to_vec()))
                });
                continue;
            }
            self.declare_item(item);
            if let Item::Type(alias) = item {
                aliases.push(alias);
            }
        }
        self.bind_imports(file, pending);
        self.resolve_aliases(file, aliases);
    }

    fn bind_imports(&mut self, file: &FileItems, mut pending: Vec<(String, Vec<String>)>) {
        let mut before = usize::MAX;
        while pending.len() < before && !pending.is_empty() {
            let waiting: HashSet<_> = pending.iter().map(|(name, _)| name.clone()).collect();
            before = pending.len();
            pending.retain(|(name, path)| {
                if waiting.contains(&path[0])
                    && !self.prefix_ready(path)
                    && *path != [name.as_str()]
                {
                    return true;
                }
                let (ty, value) = file.block_import(path, self);
                self.blocks
                    .last_mut()
                    .unwrap()
                    .bind_import(name.clone(), ty, value);
                false
            });
        }
    }

    fn prefix_ready(&self, path: &[String]) -> bool {
        path.len() > 1
            && matches!(
                self.blocks.last().unwrap().types.get(&path[0]),
                Some(LocalType::Imported(_))
            )
    }

    fn resolve_aliases(&mut self, file: &FileItems, mut aliases: Vec<&syn::ItemType>) {
        loop {
            let pending = aliases.len();
            aliases.retain(|alias| {
                let kind = file.alias(&alias.ty, self);
                if matches!(kind, LocalType::Other) {
                    return true;
                }
                self.blocks
                    .last_mut()
                    .unwrap()
                    .types
                    .insert(alias.ident.unraw().to_string(), kind);
                false
            });
            if aliases.len() == pending {
                break;
            }
        }
    }

    fn declare_item(&mut self, item: &Item) {
        let block = self.blocks.last_mut().expect("open block");
        if let Some(id) = type_ident(item) {
            block.types.insert(id.unraw().to_string(), LocalType::Other);
        }
        let mut names = Vec::new();
        item_names(item, &mut names);
        for name in names {
            self.bind(name, false);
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
            (Own::Method { name, .. }, [ty, called]) => {
                called == name
                    && (ty == "Self" || matches!(self.local_type(ty), Some(LocalType::Owner)))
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

    fn function_pointer(&self, ty: &syn::Type) -> bool {
        match ty {
            syn::Type::BareFn(_) => true,
            syn::Type::Path(path)
                if path.qself.is_none()
                    && path.path.leading_colon.is_none()
                    && path.path.segments.len() == 1 =>
            {
                let id = &path.path.segments[0].ident;
                matches!(
                    self.local_type(&id.unraw().to_string()),
                    Some(LocalType::Pointer)
                )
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

#[derive(Clone)]
enum LocalType {
    Imported(Vec<String>),
    Owner,
    Pointer,
    Other,
}

#[derive(Default)]
struct Namespaces {
    types: bool,
    values: bool,
}

pub(super) fn segments(path: &syn::Path) -> Vec<String> {
    path.segments
        .iter()
        .map(|s| s.ident.unraw().to_string())
        .collect()
}

#[derive(Default)]
pub struct FileItems {
    pub module: Vec<String>,
    type_imports: HashMap<Vec<String>, Vec<String>>,
    value_imports: HashMap<Vec<String>, Vec<String>>,
    pending: Vec<(Vec<String>, Vec<String>)>,
    declarations: HashMap<Vec<String>, Namespaces>,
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
        let mut pending = std::mem::take(&mut file.pending);
        while !pending.is_empty() {
            let waiting: HashSet<_> = pending.iter().map(|(key, _)| key.clone()).collect();
            let before = pending.len();
            pending.retain(|(key, path)| {
                let Some(target) = file.import_key(path, &waiting) else {
                    return true;
                };
                file.register_import(key, target);
                false
            });
            if pending.len() == before {
                break;
            }
        }
        file
    }

    fn import_key(&self, path: &[String], waiting: &HashSet<Vec<String>>) -> Option<Vec<String>> {
        let (leaf, prefix) = path.split_last()?;
        let mut key = Vec::new();
        for part in prefix {
            key.push(part.clone());
            if let Some(target) = self.type_imports.get(&key) {
                key.clone_from(target);
            } else if waiting.contains(&key)
                && !self.declarations.get(&key).is_some_and(|d| d.types)
            {
                return None;
            }
        }
        key.push(leaf.clone());
        (!waiting.contains(&key)).then_some(key)
    }

    fn import_namespaces(&self, key: &[String]) -> Namespaces {
        let declared = self.declarations.get(key);
        let ty = self.type_imports.contains_key(key);
        let value = self.value_imports.contains_key(key);
        Namespaces {
            types: ty || declared.map_or(!value, |d| d.types),
            values: value || declared.map_or(!ty, |d| d.values),
        }
    }

    fn register_import(&mut self, key: &[String], target: Vec<String>) {
        let namespaces = self.import_namespaces(&target);
        let ty = self.type_imports.get(&target).unwrap_or(&target);
        if namespaces.types {
            self.type_imports.insert(key.to_vec(), ty.clone());
        }
        let value = self.value_imports.get(&target).unwrap_or(&target);
        if namespaces.values {
            self.value_imports.insert(key.to_vec(), value.clone());
        }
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
        if let Item::Use(i) = item {
            imports(&i.tree, &mut vec![], &mut |path, name| {
                let key = self.absolute(&[name]);
                self.pending.push((key, self.absolute(path)));
            });
        }
        if let Some(id) = type_ident(item) {
            self.entry(id.unraw().to_string()).types = true;
        }
        let mut names = Vec::new();
        item_names(item, &mut names);
        for name in names {
            self.entry(name).values = true;
        }
    }

    fn entry(&mut self, name: String) -> &mut Namespaces {
        let mut path = self.module.clone();
        path.push(name);
        self.declarations.entry(path).or_default()
    }

    pub(super) fn resolve(&self, path: &[String]) -> Vec<String> {
        self.resolve_from(Vec::new(), &self.absolute(path))
    }

    fn resolve_from(&self, mut full: Vec<String>, path: &[String]) -> Vec<String> {
        for part in path {
            full.push(part.clone());
            if let Some(target) = self.type_imports.get(&full) {
                full.clone_from(target);
            }
        }
        full
    }

    fn owner_names(&self, path: &[String]) -> Vec<String> {
        let mut names = Vec::new();
        if let Some((name, module)) = path.split_last()
            && module == self.module
        {
            names.push(name.clone());
        }
        for (key, target) in &self.type_imports {
            if target == path
                && let Some((name, module)) = key.split_last()
                && module == self.module
            {
                names.push(name.clone());
            }
        }
        names
    }

    fn absolute(&self, path: &[String]) -> Vec<String> {
        let mut full = self.module.clone();
        for part in path {
            match part.as_str() {
                "crate" => full.clear(),
                "self" => (),
                "super" => {
                    full.pop();
                }
                _ => full.push(part.clone()),
            }
        }
        full
    }

    fn target(&self, full: &[String], own: &Own) -> LocalType {
        match own {
            Own::Method { path, .. } if path == full => LocalType::Owner,
            _ => LocalType::Other,
        }
    }

    fn alias(&self, ty: &syn::Type, frame: &Frame) -> LocalType {
        match ty {
            syn::Type::BareFn(_) => LocalType::Pointer,
            syn::Type::Path(p) if p.qself.is_none() && p.path.leading_colon.is_none() => {
                self.path_alias(&segments(&p.path), frame)
            }
            _ => LocalType::Other,
        }
    }

    fn path_alias(&self, path: &[String], frame: &Frame) -> LocalType {
        let Some(kind) = frame.local_type(&path[0]) else {
            return self.target(&self.resolve(path), &frame.own);
        };
        if path.len() == 1 {
            return kind.clone();
        }
        let LocalType::Imported(prefix) = kind else {
            return LocalType::Other;
        };
        self.target(&self.resolve_from(prefix.clone(), &path[1..]), &frame.own)
    }

    fn imported_type(&self, full: &[String], own: &Own) -> LocalType {
        match self.target(full, own) {
            LocalType::Other => LocalType::Imported(full.to_vec()),
            kind => kind,
        }
    }

    fn block_key(&self, path: &[String], frame: &Frame) -> Vec<String> {
        let (leaf, prefix) = path.split_last().unwrap();
        let mut key = if let Some((first, rest)) = prefix.split_first()
            && let Some(LocalType::Imported(base)) = frame.local_type(first)
        {
            self.resolve_from(base.clone(), rest)
        } else {
            self.resolve(prefix)
        };
        key.push(leaf.clone());
        key
    }

    fn block_import(&self, path: &[String], frame: &Frame) -> (Option<LocalType>, Option<bool>) {
        if let [source] = path {
            let mut blocks = frame.blocks.iter().rev();
            let ty = blocks.clone().find_map(|b| b.imported_types.get(source));
            let value = blocks.find_map(|b| b.imported_values.get(source));
            if ty.is_some() || value.is_some() {
                return (ty.cloned(), value.copied());
            }
        }
        self.file_binding(self.block_key(path, frame), &frame.own)
    }

    fn file_binding(&self, key: Vec<String>, own: &Own) -> (Option<LocalType>, Option<bool>) {
        let namespaces = self.import_namespaces(&key);
        let ty = self.type_imports.get(&key).unwrap_or(&key);
        let value = self.value_imports.get(&key).unwrap_or(&key);
        if self.type_imports.contains_key(&key)
            && self.value_imports.contains_key(&key)
            && ty == value
            && !self.declarations.contains_key(value)
        {
            return (None, None);
        }
        let alias = matches!(own, Own::Function {name, in_module:true}
                    if value.split_last() == Some((name, self.module.as_slice())));
        (
            namespaces.types.then(|| self.imported_type(ty, own)),
            namespaces.values.then_some(alias),
        )
    }
}

impl Block {
    fn bind_import(&mut self, name: String, ty: Option<LocalType>, value: Option<bool>) {
        if let Some(ty) = ty {
            self.imported_types.insert(name.clone(), ty.clone());
            self.types.insert(name.clone(), ty);
        }
        if let Some(alias) = value {
            self.imported_values.insert(name.clone(), alias);
            self.values.push(Binding { name, alias });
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
