//! What each name in a file stands for. Every module, and every block that declares items, is a scope, as in
//! rustc.

use std::collections::HashMap;

use syn::ext::IdentExt;
use syn::{Item, ItemMod, ItemType};

use super::imports::imports;
use super::items::{Declared, TYPE, foreign_item, plain_item, type_path};

/// A scope of the file; the default is its root module.
#[derive(Clone, Copy, PartialEq, Eq, Default)]
pub struct ScopeId(usize);

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Namespace {
    Types,
    Values,
}

/// Where a definition's path starts.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Root {
    Scope(ScopeId),
    /// Outside the file: another crate, the prelude, or a parent of the file's own module.
    External,
    TypeParameter,
    /// The self type of a trait `impl` for a type the file doesn't define, or one no path names (`&T`).
    /// Only `Self` names it.
    ForeignSelf,
}

/// What a name stands for. Two names reach the same thing when their definitions are equal.
#[derive(Clone, PartialEq, Eq)]
pub enum Def {
    Module(ScopeId),
    FnPointer,
    /// An item, or what lies below one: `[f]`, `[Type, method]`, `[Enum, Variant]`.
    Item {
        root: Root,
        path: Vec<String>,
    },
}

impl Def {
    pub fn item(root: Root, name: &str) -> Self {
        let path = vec![name.to_owned()];
        Def::Item { root, path }
    }
}

/// A name that stands for another path: an import or a type alias.
pub(super) struct Link {
    pub path: Vec<String>,
    pub types_only: bool,
}

/// What one scope declares under a name. `cfg` can repeat a name: items win over links, then the first link.
#[derive(Default)]
pub(super) struct Entry {
    pub types: Option<Def>,
    pub values: Option<Def>,
    pub links: Vec<Link>,
}

pub(super) struct Scope {
    pub parent: Option<ScopeId>,
    pub is_block: bool,
    pub names: HashMap<String, Entry>,
}

pub struct Table {
    /// What `crate` stands for: the file's root module, unless the file is a module of a larger crate.
    pub(super) crate_root: Def,
    scopes: Vec<Scope>,
}

impl Table {
    pub fn new(items: &[Item], is_crate_root: bool) -> Self {
        let crate_root = if is_crate_root {
            Def::Module(ScopeId::default())
        } else {
            Def::item(Root::External, "crate")
        };
        let mut table = Table {
            crate_root,
            scopes: Vec::new(),
        };
        let root = table.open(None, false);
        table.declare_all(root, items);
        table
    }

    /// The scope of a block in `parent`, or `None` when it declares no items.
    pub fn block<'a>(
        &mut self,
        parent: ScopeId,
        items: impl Iterator<Item = &'a Item>,
    ) -> Option<ScopeId> {
        let mut items = items.peekable();
        items.peek()?;
        let scope = self.open(Some(parent), true);
        self.declare_all(scope, items);
        Some(scope)
    }

    /// The scope of the inline module `name` that `scope` declares.
    pub fn module(&self, scope: ScopeId, name: &str) -> Option<ScopeId> {
        match self.scope(scope).names.get(name)?.types {
            Some(Def::Module(module)) => Some(module),
            _ => None,
        }
    }

    pub(super) fn scope(&self, id: ScopeId) -> &Scope {
        &self.scopes[id.0]
    }

    fn open(&mut self, parent: Option<ScopeId>, is_block: bool) -> ScopeId {
        self.scopes.push(Scope {
            parent,
            is_block,
            names: HashMap::new(),
        });
        ScopeId(self.scopes.len() - 1)
    }

    fn entry(&mut self, scope: ScopeId, name: String) -> &mut Entry {
        self.scopes[scope.0].names.entry(name).or_default()
    }

    fn declare_all<'a>(&mut self, scope: ScopeId, items: impl IntoIterator<Item = &'a Item>) {
        for item in items {
            self.declare_item(scope, item);
        }
    }

    fn declare_item(&mut self, scope: ScopeId, item: &Item) {
        match item {
            Item::Use(item) => imports(item, &mut |name, link| {
                self.entry(scope, name).links.push(link);
            }),
            Item::Type(item) => self.declare_alias(scope, item),
            Item::Mod(item) => self.declare_module(scope, item),
            Item::ForeignMod(block) => {
                for declared in block.items.iter().filter_map(foreign_item) {
                    self.declare(scope, declared);
                }
            }
            _ => {
                if let Some(declared) = plain_item(item) {
                    self.declare(scope, declared);
                }
            }
        }
    }

    fn declare(&mut self, scope: ScopeId, (id, namespaces): Declared) {
        let name = id.unraw().to_string();
        let def = Def::item(Root::Scope(scope), &name);
        let entry = self.entry(scope, name);
        for namespace in namespaces {
            let slot = match namespace {
                Namespace::Types => &mut entry.types,
                Namespace::Values => &mut entry.values,
            };
            slot.get_or_insert_with(|| def.clone());
        }
    }

    fn declare_alias(&mut self, scope: ScopeId, item: &ItemType) {
        if let Some(path) = type_path(&item.ty) {
            let types_only = true;
            let entry = self.entry(scope, item.ident.unraw().to_string());
            entry.links.push(Link { path, types_only });
        } else if matches!(*item.ty, syn::Type::BareFn(_)) {
            self.entry(scope, item.ident.unraw().to_string()).types = Some(Def::FnPointer);
        } else {
            self.declare(scope, (&item.ident, TYPE));
        }
    }

    /// Same-named inline modules, alternatives under `cfg`, share one scope.
    fn declare_module(&mut self, scope: ScopeId, item: &ItemMod) {
        let Some((_, body)) = &item.content else {
            return self.declare(scope, (&item.ident, TYPE));
        };
        let name = item.ident.unraw().to_string();
        let module = self
            .module(scope, &name)
            .unwrap_or_else(|| self.open(Some(scope), false));
        self.entry(scope, name).types = Some(Def::Module(module));
        self.declare_all(module, body);
    }
}
