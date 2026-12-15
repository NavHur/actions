import { dictionaryValueTypes } from "./dictionary-types.mjs";
import {
	aliasSubstitution,
	isBuiltIn,
	isBuiltInRecord,
	isTransparentWrapper,
	isUnappliedReferenceTo,
	typeReferenceName,
	unwrapTransparentType,
} from "./type-environment.mjs";

const OPEN_DICTIONARY = { kind: "open dictionary" };
const ANONYMOUS_OBJECT = { kind: "anonymous object" };
const GENERIC_CONTAINER = { kind: "generic container" };

const KEYWORD_TARGETS = new Map([
	["TSUnknownKeyword", { kind: "unknown" }],
	["TSObjectKeyword", { kind: "object" }],
]);

const BROAD_KEY_KEYWORDS = new Set(["TSStringKeyword", "TSNumberKeyword", "TSSymbolKeyword"]);

function hasIndexSignature(type) {
	return type.members.some((member) => member.type === "TSIndexSignature");
}

function resolvesToDictionary(type, environment, substitutions, resolvingAliases) {
	return dictionaryValueTypes(type, environment, substitutions, resolvingAliases).length > 0;
}

function literalTarget(type) {
	if (hasIndexSignature(type)) return OPEN_DICTIONARY;
	return type.members.length > 0 ? ANONYMOUS_OBJECT : null;
}

function aliasTarget(name, alias, type, environment) {
	const substitutions = aliasSubstitution(alias, type, new Map());
	if (substitutions === null) return null;
	const resolving = new Set([name]);
	if ((alias.typeParameters?.params.length ?? 0) > 0) {
		return resolvesToDictionary(alias.typeAnnotation, environment, substitutions, resolving)
			? GENERIC_CONTAINER
			: null;
	}
	return classifyAliasBroadTarget(alias.typeAnnotation, environment, substitutions, resolving);
}

function referenceTarget(type, environment) {
	const name = typeReferenceName(type);
	if (name === null) return null;
	if (isTransparentWrapper(name, environment)) {
		const wrapped = type.typeArguments?.params[0];
		return wrapped === undefined ? null : classifyWideningTarget(wrapped, environment);
	}
	if (isBuiltInRecord(name, environment)) return OPEN_DICTIONARY;
	const alias = environment.aliases.get(name);
	return alias === undefined ? null : aliasTarget(name, alias, type, environment);
}

export function classifyWideningTarget(type, environment) {
	const unwrapped = unwrapTransparentType(type);
	const keywordTarget = KEYWORD_TARGETS.get(unwrapped.type);
	if (keywordTarget !== undefined) return keywordTarget;
	switch (unwrapped.type) {
		case "TSTypeLiteral":
			return literalTarget(unwrapped);
		case "TSMappedType":
			return OPEN_DICTIONARY;
		case "TSTypeReference":
			return referenceTarget(unwrapped, environment);
		default:
			return null;
	}
}

function isBroadKeyReference(type, environment, substitutions) {
	const name = typeReferenceName(type);
	if (name === null) return false;
	const substitution = substitutions.get(name);
	if (substitution !== undefined && !isUnappliedReferenceTo(substitution, name)) {
		return isBroadMappedKey(substitution, environment, substitutions);
	}
	return name === "PropertyKey" && isBuiltIn(name, environment);
}

function isBroadMappedKey(type, environment, substitutions) {
	const unwrapped = unwrapTransparentType(type);
	if (BROAD_KEY_KEYWORDS.has(unwrapped.type)) return true;
	if (unwrapped.type === "TSUnionType") {
		return unwrapped.types.every((member) => isBroadMappedKey(member, environment, substitutions));
	}
	return unwrapped.type === "TSTypeReference"
		? isBroadKeyReference(unwrapped, environment, substitutions)
		: false;
}

function substitutedBroadTarget(name, substitution, environment, substitutions, resolvingAliases) {
	return isUnappliedReferenceTo(substitution, name)
		? null
		: classifyAliasBroadTarget(substitution, environment, substitutions, resolvingAliases);
}

function referencedAliasBroadTarget(name, type, environment, substitutions, resolvingAliases) {
	const alias = environment.aliases.get(name);
	if (alias === undefined || resolvingAliases.has(name)) return null;
	const nextSubstitutions = aliasSubstitution(alias, type, substitutions);
	if (nextSubstitutions === null) return null;
	const nextResolving = new Set(resolvingAliases);
	nextResolving.add(name);
	return classifyAliasBroadTarget(
		alias.typeAnnotation,
		environment,
		nextSubstitutions,
		nextResolving,
	);
}

function wrappedBroadTarget(type, environment, substitutions, resolvingAliases) {
	const wrapped = type.typeArguments?.params[0];
	return wrapped === undefined
		? null
		: classifyAliasBroadTarget(wrapped, environment, substitutions, resolvingAliases);
}

function aliasReferenceBroadTarget(type, environment, substitutions, resolvingAliases) {
	const name = typeReferenceName(type);
	if (name === null) return null;
	const substitution = substitutions.get(name);
	if (substitution !== undefined) {
		return substitutedBroadTarget(name, substitution, environment, substitutions, resolvingAliases);
	}
	if (isTransparentWrapper(name, environment)) {
		return wrappedBroadTarget(type, environment, substitutions, resolvingAliases);
	}
	if (isBuiltInRecord(name, environment)) return OPEN_DICTIONARY;
	return referencedAliasBroadTarget(name, type, environment, substitutions, resolvingAliases);
}

function classifyAliasBroadTarget(type, environment, substitutions, resolvingAliases) {
	const unwrapped = unwrapTransparentType(type);
	const keywordTarget = KEYWORD_TARGETS.get(unwrapped.type);
	if (keywordTarget !== undefined) return keywordTarget;
	switch (unwrapped.type) {
		case "TSTypeLiteral":
			return hasIndexSignature(unwrapped) ? OPEN_DICTIONARY : null;
		case "TSMappedType":
			return isBroadMappedKey(unwrapped.constraint, environment, substitutions)
				? OPEN_DICTIONARY
				: null;
		case "TSTypeReference":
			return aliasReferenceBroadTarget(unwrapped, environment, substitutions, resolvingAliases);
		default:
			return null;
	}
}
