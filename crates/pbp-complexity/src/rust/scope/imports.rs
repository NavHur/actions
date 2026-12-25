//! The links a `use` declaration makes: each name it binds, and the path that name stands for.

use syn::UseTree;
use syn::ext::IdentExt;

use super::table::Link;

/// Bind every name a `use` declares. A glob names nothing, so it binds nothing.
pub(super) fn imports(item: &syn::ItemUse, bind: &mut impl FnMut(String, Link)) {
    let mut path = Vec::new();
    if item.leading_colon.is_some() {
        path.push("::".to_owned());
    }
    walk(&item.tree, &mut path, bind);
}

fn walk(tree: &UseTree, path: &mut Vec<String>, bind: &mut impl FnMut(String, Link)) {
    match tree {
        UseTree::Path(p) => {
            path.push(p.ident.unraw().to_string());
            walk(&p.tree, path, bind);
            path.pop();
        }
        UseTree::Group(g) => {
            for child in &g.items {
                walk(child, path, bind);
            }
        }
        UseTree::Name(n) => leaf(path, &n.ident, None, bind),
        UseTree::Rename(r) => leaf(path, &r.ident, Some(&r.rename), bind),
        UseTree::Glob(_) => {}
    }
}

fn leaf(
    prefix: &[String],
    id: &syn::Ident,
    rename: Option<&syn::Ident>,
    bind: &mut impl FnMut(String, Link),
) {
    // `a::b::{self}` is `a::b` in the type namespace alone.
    let types_only = id == "self" && !prefix.is_empty();
    let mut path = prefix.to_vec();
    if !types_only {
        path.push(id.unraw().to_string());
    }
    let name = rename.map(|name| name.unraw().to_string());
    if let Some(name) = name.or_else(|| path.last().cloned()) {
        bind(name, Link { path, types_only });
    }
}
