//! The names items declare, and the paths types are written as.

use syn::ext::IdentExt;
use syn::{Fields, ForeignItem, Ident, Item};

use super::table::Namespace;

pub(super) const TYPE: &[Namespace] = &[Namespace::Types];
const VALUE: &[Namespace] = &[Namespace::Values];
const BOTH: &[Namespace] = &[Namespace::Types, Namespace::Values];

/// The name an item declares, and in which namespaces.
pub(super) type Declared<'a> = (&'a Ident, &'static [Namespace]);

pub(super) fn plain_item(item: &Item) -> Option<Declared<'_>> {
    Some(match item {
        Item::Fn(i) => (&i.sig.ident, VALUE),
        Item::Const(i) => (&i.ident, VALUE),
        Item::Static(i) => (&i.ident, VALUE),
        Item::Struct(i) if matches!(i.fields, Fields::Named(_)) => (&i.ident, TYPE),
        Item::Struct(i) => (&i.ident, BOTH),
        Item::Enum(i) => (&i.ident, TYPE),
        Item::Union(i) => (&i.ident, TYPE),
        Item::Trait(i) => (&i.ident, TYPE),
        _ => return None,
    })
}

pub(super) fn foreign_item(item: &ForeignItem) -> Option<Declared<'_>> {
    Some(match item {
        ForeignItem::Fn(i) => (&i.sig.ident, VALUE),
        ForeignItem::Static(i) => (&i.ident, VALUE),
        ForeignItem::Type(i) => (&i.ident, TYPE),
        _ => return None,
    })
}

/// The segments of a path, led by `::` when it starts from the crates instead of the current scope.
pub fn segments(path: &syn::Path) -> Vec<String> {
    let leading = path.leading_colon.map(|_| "::".to_owned());
    let names = path.segments.iter().map(|s| s.ident.unraw().to_string());
    leading.into_iter().chain(names).collect()
}

/// The path a type is written as, unless it is qualified (`<T as U>::V`) or not a path.
pub fn type_path(ty: &syn::Type) -> Option<Vec<String>> {
    match ty {
        syn::Type::Path(path) if path.qself.is_none() => Some(segments(&path.path)),
        _ => None,
    }
}
