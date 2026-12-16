use syn::UseTree;
use syn::ext::IdentExt;

pub(super) fn imports(
    tree: &UseTree,
    path: &mut Vec<String>,
    bind: &mut impl FnMut(&[String], String),
) {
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
