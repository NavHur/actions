import {
	aliasSubstitution,
	isBuiltIn,
	isBuiltInRecord,
	isTransparentWrapper,
	isUnappliedReferenceTo,
	typeReferenceName,
	unwrapTransparentType,
} from "./type-environment.mjs";

function isNeverType(type) {
	return unwrapTransparentType(type).type === "TSNeverKeyword";
}

function isEffectivelyEmptyMember(member) {
	return (
		member.type === "TSPropertySignature" &&
		member.optional === true &&
		member.typeAnnotation !== null &&
		member.typeAnnotation !== undefined &&
		isNeverType(member.typeAnnotation.typeAnnotation)
	);
}

function isEffectivelyEmptyTypeLiteral(type) {
	return type.members.length === 0 || type.members.every(isEffectivelyEmptyMember);
}

function isEffectivelyEmptyInterface(declarations) {
	if (declarations.length !== 1) return false;
	const [type] = declarations;
	return (
		type !== undefined &&
		type.extends.length === 0 &&
		(type.body.body.length === 0 || type.body.body.every(isEffectivelyEmptyMember))
	);
}

const UNSAFE_KEYWORDS = new Map([
	["TSUnknownKeyword", "unknown"],
	["TSAnyKeyword", "any"],
	["TSObjectKeyword", "object"],
]);

/** Pick and Omit are dictionaries exactly when their source type is. */
const SOURCE_SELECTORS = new Set(["Pick", "Omit"]);

function isSourceSelector(name, environment) {
	return SOURCE_SELECTORS.has(name) && isBuiltIn(name, environment);
}

function unsafeUnionValue(type, environment, substitutions, resolvingAliases) {
	const hasUnsafeMember = type.types.some(
		(member) => unsafeDirectValue(member, environment, substitutions, resolvingAliases) !== null,
	);
	return hasUnsafeMember ? "union" : null;
}

function unsafeIntersectionValue(type, environment, substitutions, resolvingAliases) {
	const members = type.types.map((member) =>
		unsafeDirectValue(member, environment, substitutions, resolvingAliases),
	);
	if (members.includes("any")) return "any";
	const [first = null] = members;
	return members.every((member) => member !== null) ? first : null;
}

function unsafeInterfaceValue(declarations) {
	return isEffectivelyEmptyInterface(declarations) ? "empty-object" : null;
}

function unsafeAliasValue(name, type, environment, substitutions, resolvingAliases) {
	const alias = environment.aliases.get(name);
	if (alias === undefined || resolvingAliases.has(name)) return null;
	const nextSubstitutions = aliasSubstitution(alias, type, substitutions);
	if (nextSubstitutions === null) return null;
	const nextResolving = new Set(resolvingAliases);
	nextResolving.add(name);
	return unsafeDirectValue(alias.typeAnnotation, environment, nextSubstitutions, nextResolving);
}

function unsafeWrappedValue(type, environment, substitutions, resolvingAliases) {
	const wrapped = type.typeArguments?.params[0];
	return wrapped === undefined
		? null
		: unsafeDirectValue(wrapped, environment, substitutions, resolvingAliases);
}

function unsafeSubstitutedValue(name, substitution, environment, substitutions, resolvingAliases) {
	return isUnappliedReferenceTo(substitution, name)
		? null
		: unsafeDirectValue(substitution, environment, substitutions, resolvingAliases);
}

function unsafeReferenceValue(type, environment, substitutions, resolvingAliases) {
	const name = typeReferenceName(type);
	if (name === null) return null;
	if (isTransparentWrapper(name, environment)) {
		return unsafeWrappedValue(type, environment, substitutions, resolvingAliases);
	}
	const substitution = substitutions.get(name);
	if (substitution !== undefined) {
		return unsafeSubstitutedValue(name, substitution, environment, substitutions, resolvingAliases);
	}
	const interfaceDeclarations = environment.interfaces.get(name);
	if (interfaceDeclarations !== undefined) return unsafeInterfaceValue(interfaceDeclarations);
	return unsafeAliasValue(name, type, environment, substitutions, resolvingAliases);
}

function unsafeDirectValue(type, environment, substitutions, resolvingAliases) {
	const unwrapped = unwrapTransparentType(type);
	const keywordValue = UNSAFE_KEYWORDS.get(unwrapped.type);
	if (keywordValue !== undefined) return keywordValue;
	switch (unwrapped.type) {
		case "TSTypeLiteral":
			return isEffectivelyEmptyTypeLiteral(unwrapped) ? "empty-object" : null;
		case "TSUnionType":
			return unsafeUnionValue(unwrapped, environment, substitutions, resolvingAliases);
		case "TSIntersectionType":
			return unsafeIntersectionValue(unwrapped, environment, substitutions, resolvingAliases);
		case "TSTypeReference":
			return unsafeReferenceValue(unwrapped, environment, substitutions, resolvingAliases);
		default:
			return null;
	}
}

function indexSignatureValueTypes(type, substitutions) {
	return type.members.flatMap((member) =>
		member.type === "TSIndexSignature" && member.typeAnnotation !== null
			? [{ type: member.typeAnnotation.typeAnnotation, substitutions }]
			: [],
	);
}

function mappedValueTypes(type, substitutions) {
	return type.typeAnnotation === null ? [] : [{ type: type.typeAnnotation, substitutions }];
}

/** The dictionaries behind a built-in wrapper or source selector, through its first type argument. */
function firstArgumentValueTypes(type, environment, substitutions, resolvingAliases) {
	const source = type.typeArguments?.params[0];
	return source === undefined
		? []
		: dictionaryValueTypes(source, environment, substitutions, resolvingAliases);
}

function recordValueTypes(type, substitutions) {
	const value = type.typeArguments?.params[1] ?? null;
	return value === null ? [] : [{ type: value, substitutions }];
}

function aliasValueTypes(name, type, environment, substitutions, resolvingAliases) {
	const alias = environment.aliases.get(name);
	if (alias === undefined || resolvingAliases.has(name)) return [];
	const nextSubstitutions = aliasSubstitution(alias, type, substitutions);
	if (nextSubstitutions === null) return [];
	const nextResolving = new Set(resolvingAliases);
	nextResolving.add(name);
	return dictionaryValueTypes(alias.typeAnnotation, environment, nextSubstitutions, nextResolving);
}

function substitutedValueTypes(name, substitution, environment, substitutions, resolvingAliases) {
	return isUnappliedReferenceTo(substitution, name)
		? []
		: dictionaryValueTypes(substitution, environment, substitutions, resolvingAliases);
}

function referenceValueTypes(type, environment, substitutions, resolvingAliases) {
	const name = typeReferenceName(type);
	if (name === null) return [];
	const substitution = substitutions.get(name);
	if (substitution !== undefined) {
		return substitutedValueTypes(name, substitution, environment, substitutions, resolvingAliases);
	}
	if (isTransparentWrapper(name, environment) || isSourceSelector(name, environment)) {
		return firstArgumentValueTypes(type, environment, substitutions, resolvingAliases);
	}
	if (isBuiltInRecord(name, environment)) return recordValueTypes(type, substitutions);
	return aliasValueTypes(name, type, environment, substitutions, resolvingAliases);
}

export function dictionaryValueTypes(type, environment, substitutions, resolvingAliases) {
	const unwrapped = unwrapTransparentType(type);
	switch (unwrapped.type) {
		case "TSTypeLiteral":
			return indexSignatureValueTypes(unwrapped, substitutions);
		case "TSMappedType":
			return mappedValueTypes(unwrapped, substitutions);
		case "TSTypeReference":
			return referenceValueTypes(unwrapped, environment, substitutions, resolvingAliases);
		default:
			return [];
	}
}

export function classifyUnsafeDictionaryValue(valueType, environment) {
	const unsafeValue = unsafeDirectValue(valueType, environment, new Map(), new Set());
	return unsafeValue === null ? null : { kind: "unsafe-dictionary", unsafeValue };
}

export function classifyUnsafeDictionary(type, environment) {
	for (const valueType of dictionaryValueTypes(type, environment, new Map(), new Set())) {
		const unsafeValue = unsafeDirectValue(
			valueType.type,
			environment,
			valueType.substitutions,
			new Set(),
		);
		if (unsafeValue !== null) return { kind: "unsafe-dictionary", unsafeValue };
	}
	return null;
}
