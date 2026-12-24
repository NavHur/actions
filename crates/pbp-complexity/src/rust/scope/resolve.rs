//! Follow a path through the table's scopes, imports, and type aliases, one namespace at a time.
//!
//! ceiling: glob imports are not followed. Looking their names up in a same-file module is the upgrade.

use super::table::{Def, Entry, Link, Namespace, Root, Scope, ScopeId, Table};

impl Namespace {
    fn other(self) -> Self {
        match self {
            Namespace::Types => Namespace::Values,
            Namespace::Values => Namespace::Types,
        }
    }

    /// The namespace of a path's first segment: only the last one can be a value.
    pub fn of_first(self, rest: &[String]) -> Self {
        if rest.is_empty() {
            self
        } else {
            Namespace::Types
        }
    }
}

impl Entry {
    fn item(&self, namespace: Namespace) -> Option<&Def> {
        match namespace {
            Namespace::Types => self.types.as_ref(),
            Namespace::Values => self.values.as_ref(),
        }
    }
}

impl Scope {
    /// The scope a name is looked up in next: a module doesn't see the names around it.
    fn enclosing(&self) -> Option<ScopeId> {
        self.parent.filter(|_| self.is_block)
    }
}

impl Table {
    /// What `path` stands for when written in `scope`, or `None` when it has no meaning in this namespace.
    pub fn resolve(&self, scope: ScopeId, path: &[String], namespace: Namespace) -> Option<Def> {
        Resolver::new(self).path(scope, path, namespace)
    }

    /// What `rest` stands for below `def`.
    pub fn descend(&self, def: Def, rest: &[String], namespace: Namespace) -> Option<Def> {
        Resolver::new(self).descend(def, rest, namespace)
    }

    /// Whether `scope` itself binds `name`.
    pub fn binds(&self, scope: ScopeId, name: &str, namespace: Namespace) -> bool {
        Resolver::new(self).member(scope, name, namespace).is_some()
    }

    fn nearest_module(&self, mut scope: ScopeId) -> ScopeId {
        while let Some(enclosing) = self.scope(scope).enclosing() {
            scope = enclosing;
        }
        scope
    }

    fn parent_module(&self, module: ScopeId) -> Def {
        match self.scope(module).parent {
            Some(parent) => Def::Module(self.nearest_module(parent)),
            None => Def::item(Root::External, "super"),
        }
    }
}

struct Resolver<'t> {
    table: &'t Table,
    /// The links being followed. None supplies its own path, so `use n::f as n` looks further out for `n`.
    active: Vec<&'t Link>,
    /// Links left to follow.
    fuel: usize,
}

/// ceiling: a lookup that needs more links than this finds nothing. Real files need a handful, but `cfg`
/// alternatives that import each other multiply. Remembering failed lookups is the upgrade.
const MAX_LINKS_FOLLOWED: usize = 1000;

impl<'t> Resolver<'t> {
    fn new(table: &'t Table) -> Self {
        Resolver {
            table,
            active: Vec::new(),
            fuel: MAX_LINKS_FOLLOWED,
        }
    }

    fn path(&mut self, scope: ScopeId, path: &[String], namespace: Namespace) -> Option<Def> {
        let (first, rest) = path.split_first()?;
        let start = self.first(scope, first, namespace.of_first(rest))?;
        self.descend(start, rest, namespace)
    }

    fn first(&mut self, scope: ScopeId, name: &str, namespace: Namespace) -> Option<Def> {
        let module = self.table.nearest_module(scope);
        match name {
            "crate" => Some(self.table.crate_root.clone()),
            "self" => Some(Def::Module(module)),
            "super" => Some(self.table.parent_module(module)),
            "::" => Some(Def::Item {
                root: Root::External,
                path: Vec::new(),
            }),
            _ => self.lexical(scope, name, namespace).or_else(|| {
                let elsewhere = self.lexical(scope, name, namespace.other());
                undeclared(Root::External, name, elsewhere)
            }),
        }
    }

    fn lexical(&mut self, scope: ScopeId, name: &str, namespace: Namespace) -> Option<Def> {
        let table = self.table;
        std::iter::successors(Some(scope), |&scope| table.scope(scope).enclosing())
            .find_map(|scope| self.member(scope, name, namespace))
    }

    fn member(&mut self, scope: ScopeId, name: &str, namespace: Namespace) -> Option<Def> {
        let entry = self.table.scope(scope).names.get(name)?;
        entry.item(namespace).cloned().or_else(|| {
            let mut links = entry.links.iter();
            links.find_map(|link| self.follow(scope, link, namespace))
        })
    }

    fn follow(&mut self, scope: ScopeId, link: &'t Link, namespace: Namespace) -> Option<Def> {
        let excluded = link.types_only && namespace == Namespace::Values;
        if excluded
            || self.fuel == 0
            || self.active.iter().any(|active| std::ptr::eq(*active, link))
        {
            return None;
        }
        self.fuel -= 1;
        self.active.push(link);
        let def = self.path(scope, &link.path, namespace);
        self.active.pop();
        def
    }

    fn descend(&mut self, def: Def, rest: &[String], namespace: Namespace) -> Option<Def> {
        let Some((leaf, prefix)) = rest.split_last() else {
            return Some(def);
        };
        let parent = prefix
            .iter()
            .try_fold(def, |def, name| self.step(def, name, Namespace::Types))?;
        self.step(parent, leaf, namespace)
    }

    fn step(&mut self, def: Def, name: &str, namespace: Namespace) -> Option<Def> {
        match def {
            Def::Module(module) if name == "super" => Some(self.table.parent_module(module)),
            Def::Module(module) => self.member(module, name, namespace).or_else(|| {
                let elsewhere = self.member(module, name, namespace.other());
                undeclared(Root::Scope(module), name, elsewhere)
            }),
            Def::FnPointer => None,
            Def::Item { root, mut path } => {
                path.push(name.to_owned());
                Some(Def::Item { root, path })
            }
        }
    }
}

/// A name the file doesn't declare (another crate's, a macro's, a glob's) may have both meanings. One that is
/// declared `elsewhere`, in the other namespace alone, has no meaning in this one.
fn undeclared(root: Root, name: &str, elsewhere: Option<Def>) -> Option<Def> {
    elsewhere.is_none().then(|| Def::item(root, name))
}
