const BUILT_INS = new Set([
	"Record",
	"Readonly",
	"Partial",
	"Required",
	"Pick",
	"Omit",
	"PropertyKey",
	"NonNullable",
]);
const TRANSPARENT_WRAPPERS = new Set(["Readonly", "Partial", "Required", "NonNullable"]);

function declaredStatement(statement) {
	return statement.type === "ExportNamedDeclaration" ||
		statement.type === "ExportDefaultDeclaration"
		? (statement.declaration ?? null)
		: statement;
}

function shadowIfBuiltIn(environment, name) {
	if (BUILT_INS.has(name)) environment.shadowedBuiltIns.add(name);
}

function declareAlias(environment, declaration) {
	const name = declaration.id.name;
	if (environment.aliases.has(name)) environment.shadowedBuiltIns.add(name);
	else environment.aliases.set(name, declaration);
	shadowIfBuiltIn(environment, name);
}

function declareInterface(environment, declaration) {
	const name = declaration.id.name;
	const declarations = environment.interfaces.get(name) ?? [];
	declarations.push(declaration);
	environment.interfaces.set(name, declarations);
	shadowIfBuiltIn(environment, name);
}

function declareImports(environment, declaration) {
	for (const specifier of declaration.specifiers)
		shadowIfBuiltIn(environment, specifier.local.name);
}

function declareStatement(environment, declaration) {
	switch (declaration?.type) {
		case "ImportDeclaration":
			return declareImports(environment, declaration);
		case "TSTypeAliasDeclaration":
			return declareAlias(environment, declaration);
		case "TSInterfaceDeclaration":
			return declareInterface(environment, declaration);
		case "TSEnumDeclaration":
			return shadowIfBuiltIn(environment, declaration.id.name);
		case "ClassDeclaration":
		case "FunctionDeclaration":
			if (declaration.id !== null) shadowIfBuiltIn(environment, declaration.id.name);
			return;
		default:
			return;
	}
}

export function createTypeEnvironment(program) {
	const environment = {
		aliases: new Map(),
		interfaces: new Map(),
		shadowedBuiltIns: new Set(),
	};
	for (const statement of program.body) declareStatement(environment, declaredStatement(statement));
	return environment;
}

export function typeReferenceName(type) {
	return type.typeName.type === "Identifier" ? type.typeName.name : null;
}

export function isBuiltIn(name, environment) {
	return BUILT_INS.has(name) && !environment.shadowedBuiltIns.has(name);
}

/** A built-in wrapper such as `Readonly` whose first type argument is the type it stands for. */
export function isTransparentWrapper(name, environment) {
	return TRANSPARENT_WRAPPERS.has(name) && isBuiltIn(name, environment);
}

export function isBuiltInRecord(name, environment) {
	return name === "Record" && isBuiltIn(name, environment);
}

export function isUnappliedReferenceTo(type, name) {
	const unwrapped = unwrapTransparentType(type);
	return (
		unwrapped.type === "TSTypeReference" &&
		typeReferenceName(unwrapped) === name &&
		(unwrapped.typeArguments === null ||
			unwrapped.typeArguments === undefined ||
			unwrapped.typeArguments.params.length === 0)
	);
}

export function unwrapTransparentType(type) {
	let current = type;
	while (
		current.type === "TSParenthesizedType" ||
		(current.type === "TSTypeOperator" && current.operator === "readonly")
	) {
		current = current.typeAnnotation;
	}
	return current;
}

function resolvedSubstitutionArgument(type, base, resolving = new Set()) {
	const unwrapped = unwrapTransparentType(type);
	if (unwrapped.type !== "TSTypeReference") return type;
	const name = typeReferenceName(unwrapped);
	if (name === null || resolving.has(name)) return type;
	const substitution = base.get(name);
	if (substitution === undefined) return type;
	const nextResolving = new Set(resolving);
	nextResolving.add(name);
	return resolvedSubstitutionArgument(substitution, base, nextResolving);
}

export function aliasSubstitution(alias, type, base) {
	const parameters = alias.typeParameters?.params ?? [];
	const arguments_ = type.typeArguments?.params ?? [];
	const next = new Map(base);
	for (const [index, parameter] of parameters.entries()) {
		const argument = arguments_[index] ?? parameter.default;
		if (argument === null || argument === undefined) return null;
		next.set(parameter.name.name, resolvedSubstitutionArgument(argument, next));
	}
	return next;
}
