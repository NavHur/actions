import { parameterAnnotation, parameterVisitors } from "../shared/parameters.mjs";
import { lexicalTypeParameterNames } from "../shared/lexical-type-parameters.mjs";
import {
	isGenericAlias,
	referencedAliasName,
	topLevelTypeAliases,
} from "../shared/type-aliases.mjs";

function parameterName(parameter, sourceCode) {
	return parameter.type === "Identifier"
		? parameter.name
		: sourceCode.getText(parameter).replace(/\s*:\s*object\s*$/u, "");
}

function referenceResolvesToObject(type, aliases, shadowedAliases, visited) {
	const name = referencedAliasName(type);
	if (name === null || visited.has(name) || shadowedAliases.has(name)) return false;
	const alias = aliases.get(name);
	return (
		alias !== undefined &&
		resolvesToObject(alias, aliases, new Set(), new Set(visited).add(name))
	);
}

function resolvesToObject(type, aliases, shadowedAliases, visited) {
	switch (type.type) {
		case "TSObjectKeyword":
			return true;
		case "TSParenthesizedType":
			return resolvesToObject(type.typeAnnotation, aliases, shadowedAliases, visited);
		case "TSUnionType":
			return type.types.some((member) =>
				resolvesToObject(member, aliases, shadowedAliases, visited),
			);
		case "TSTypeReference":
			return referenceResolvesToObject(type, aliases, shadowedAliases, visited);
		default:
			return false;
	}
}

function plainAliasTypes(program) {
	return new Map(
		topLevelTypeAliases(program)
			.filter((alias) => !isGenericAlias(alias))
			.map((alias) => [alias.id.name, alias.typeAnnotation]),
	);
}

/** The annotated type of a parameter when it resolves to `object`. */
function objectAnnotationType(parameter, aliases, shadowedAliases) {
	const annotation = parameterAnnotation(parameter);
	if (annotation === null || annotation === undefined) return null;
	const resolves = resolvesToObject(annotation.typeAnnotation, aliases, shadowedAliases, new Set());
	return resolves ? annotation.typeAnnotation : null;
}

function checkParameters(context, state, node) {
	const shadowedAliases = lexicalTypeParameterNames(node, context.sourceCode.visitorKeys);
	for (const parameter of node.params) {
		const type = objectAnnotationType(parameter, state.aliases, shadowedAliases);
		if (type === null) continue;
		context.report({
			node: type,
			messageId: "objectParameter",
			data: { parameter: parameterName(parameter, context.sourceCode) },
		});
	}
}

/** Ban the broad object type on function inputs, including local aliases to object. */
export const noObjectParametersRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow object function parameters; inputs must use an owner-provided type and be parsed at their boundary.",
		},
		messages: {
			objectParameter:
				"Parameter `{{parameter}}` uses the broad `object` type. Accept a named owner type; parse external input at its boundary before calling this function.",
		},
	},
	createOnce(context) {
		const state = { aliases: new Map() };
		const check = (node) => checkParameters(context, state, node);

		return {
			Program(node) {
				state.aliases = plainAliasTypes(node);
			},
			...parameterVisitors(check),
		};
	},
};
