import { resolveVariable } from "../../function-identity.mjs";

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

export function createTypeEnvironment(program, sourceCode) {
	const environment = {
		sourceCode,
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

export function moduleReferenceName(type, environment) {
	const name = typeReferenceName(type);
	if (name === null) return null;
	const variable = resolveVariable(environment.sourceCode, type.typeName);
	if (variable === null || variable.scope.type === "module" || variable.scope.type === "global")
		return name;
	return null;
}

export function substitutionFor(type, environment, substitutions) {
	if (!substitutions.size || type.typeName.type !== "Identifier") return undefined;
	const variable = resolveVariable(environment.sourceCode, type.typeName);
	return substitutions.get(variable?.defs[0]?.node);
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

export function aliasSubstitution(alias, type, base) {
	const parameters = alias.typeParameters?.params ?? [];
	const arguments_ = type.typeArguments?.params ?? [];
	const next = new Map();
	for (const [index, parameter] of parameters.entries()) {
		const argument = arguments_[index] ?? parameter.default;
		if (argument == null) return null;
		// Explicit arguments bind in the caller. Defaults see only preceding parameters.
		const substitutions = arguments_[index] ? base : new Map(next);
		next.set(parameter, { type: argument, substitutions });
	}
	return next;
}
