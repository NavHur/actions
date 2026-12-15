import { lexicalTypeParameterNames } from "../shared/lexical-type-parameters.mjs";
import { plainAlias, referencedAliasName, topLevelAliasesByName } from "../shared/type-aliases.mjs";

const PROMISE_NAMES = new Set(["Promise", "PromiseLike"]);

function isPromiseReference(type) {
	return type.typeName.type === "Identifier" && PROMISE_NAMES.has(type.typeName.name);
}

function referenceResolvesToUnknown(type, aliases, shadowedAliases, visited) {
	if (isPromiseReference(type)) {
		const value = type.typeArguments?.params[0];
		return value !== undefined && resolvesToUnknown(value, aliases, shadowedAliases, visited);
	}
	const name = referencedAliasName(type);
	if (name === null || visited.has(name) || shadowedAliases.has(name)) return false;
	const alias = plainAlias(aliases, name);
	return (
		alias !== null &&
		resolvesToUnknown(alias.typeAnnotation, aliases, shadowedAliases, new Set(visited).add(name))
	);
}

function resolvesToUnknown(type, aliases, shadowedAliases, visited) {
	switch (type.type) {
		case "TSUnknownKeyword":
			return true;
		case "TSParenthesizedType":
			return resolvesToUnknown(type.typeAnnotation, aliases, shadowedAliases, visited);
		case "TSUnionType":
			return type.types.some((member) =>
				resolvesToUnknown(member, aliases, shadowedAliases, visited),
			);
		case "TSTypeReference":
			return referenceResolvesToUnknown(type, aliases, shadowedAliases, visited);
		default:
			return false;
	}
}

function checkReturnType(context, state, node) {
	const annotation = node.returnType;
	if (annotation === null || annotation === undefined) return;
	const shadowedAliases = lexicalTypeParameterNames(node, context.sourceCode.visitorKeys);
	if (!resolvesToUnknown(annotation.typeAnnotation, state.aliases, shadowedAliases, new Set())) {
		return;
	}
	context.report({ node: annotation.typeAnnotation, messageId: "unknownReturn" });
}

/** Ban function contracts that return unknown instead of a parsed domain type. */
export const noUnknownReturnsRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow functions whose explicit return contract is unknown or Promise<unknown>.",
		},
		messages: {
			unknownReturn:
				"This function exposes `unknown` to its caller. Parse the value at its boundary and return a named domain type.",
		},
	},
	createOnce(context) {
		const state = { aliases: new Map() };
		const check = (node) => checkReturnType(context, state, node);

		return {
			Program(node) {
				state.aliases = topLevelAliasesByName(node);
			},
			ArrowFunctionExpression: check,
			FunctionDeclaration: check,
			FunctionExpression: check,
			TSCallSignatureDeclaration: check,
			TSConstructSignatureDeclaration: check,
			TSConstructorType: check,
			TSDeclareFunction: check,
			TSEmptyBodyFunctionExpression: check,
			TSFunctionType: check,
			TSMethodSignature: check,
		};
	},
};
