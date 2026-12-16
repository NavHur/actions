function hasTypeArguments(type) {
	return (type.typeArguments?.params.length ?? 0) > 0;
}

/** The name of a bare, unapplied alias reference, through parentheses. */
export function referencedAliasName(type) {
	if (type.type === "TSParenthesizedType") return referencedAliasName(type.typeAnnotation);
	if (type.type !== "TSTypeReference" || type.typeName.type !== "Identifier") return null;
	return hasTypeArguments(type) ? null : type.typeName.name;
}

export function isGenericAlias(alias) {
	return alias.typeParameters !== null && alias.typeParameters !== undefined;
}

/** The alias declared under a name, unless it takes type parameters. */
export function plainAlias(aliases, name) {
	const alias = aliases.get(name);
	return alias === undefined || isGenericAlias(alias) ? null : alias;
}

/** Type aliases declared at the top of a module, exported or not, in source order. */
export function topLevelTypeAliases(program) {
	return program.body.flatMap((statement) => {
		const declaration =
			statement.type === "ExportNamedDeclaration" ? statement.declaration : statement;
		return declaration?.type === "TSTypeAliasDeclaration" ? [declaration] : [];
	});
}

/** Later declarations of a name replace earlier ones, keeping the first one's position. */
export function topLevelAliasesByName(program) {
	return new Map(topLevelTypeAliases(program).map((alias) => [alias.id.name, alias]));
}
