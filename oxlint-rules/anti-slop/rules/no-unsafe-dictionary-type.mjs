import {
	classifyUnsafeDictionary,
	classifyUnsafeDictionaryValue,
} from "../shared/dictionary-types.mjs";
import { createTypeEnvironment } from "../shared/type-environment.mjs";

const typeNodeKinds = new Set([
	"JSDocNonNullableType",
	"JSDocNullableType",
	"JSDocUnknownType",
	"TSAnyKeyword",
	"TSArrayType",
	"TSBigIntKeyword",
	"TSBooleanKeyword",
	"TSConditionalType",
	"TSConstructorType",
	"TSFunctionType",
	"TSImportType",
	"TSIndexedAccessType",
	"TSInferType",
	"TSIntersectionType",
	"TSIntrinsicKeyword",
	"TSLiteralType",
	"TSMappedType",
	"TSNamedTupleMember",
	"TSNeverKeyword",
	"TSNullKeyword",
	"TSNumberKeyword",
	"TSObjectKeyword",
	"TSParenthesizedType",
	"TSStringKeyword",
	"TSSymbolKeyword",
	"TSTemplateLiteralType",
	"TSThisType",
	"TSTupleType",
	"TSTypeLiteral",
	"TSTypeOperator",
	"TSTypePredicate",
	"TSTypeQuery",
	"TSTypeReference",
	"TSUndefinedKeyword",
	"TSUnionType",
	"TSUnknownKeyword",
	"TSVoidKeyword",
]);

function isTypeNode(node) {
	return typeNodeKinds.has(node.type);
}

function typeReferenceName(type) {
	return type.typeName.type === "Identifier" ? type.typeName.name : null;
}

function isInsideTypeAliasDeclaration(node) {
	let current = node.parent;
	while (current !== null && current.type !== "Program") {
		if (current.type === "TSTypeAliasDeclaration") return true;
		current = current.parent;
	}
	return false;
}

function isPlainAliasConsumerUse(node, environment) {
	if (node.type !== "TSTypeReference" || node.typeArguments?.params.length) return false;
	const name = typeReferenceName(node);
	return name !== null && environment.aliases.has(name) && !isInsideTypeAliasDeclaration(node);
}

function hasUnsafeTypeAncestor(node, environment) {
	let current = node.parent;
	while (current !== null && current.type !== "Program") {
		if (isTypeNode(current) && classifyUnsafeDictionary(current, environment) !== null) return true;
		current = current.parent;
	}
	return false;
}

function shouldReportType(node, environment) {
	if (isPlainAliasConsumerUse(node, environment)) return false;
	if (classifyUnsafeDictionary(node, environment) === null) return false;
	return !hasUnsafeTypeAncestor(node, environment);
}

function reportUnsafe(context, node, value) {
	context.report({ node, messageId: "unsafeDictionary", data: { value } });
}

function reportIfUnsafe(context, state, node) {
	if (state.environment === null || !shouldReportType(node, state.environment)) return;
	const unsafe = classifyUnsafeDictionary(node, state.environment);
	if (unsafe === null) return;
	reportUnsafe(context, node, unsafe.unsafeValue);
}

function reportIndexSignature(context, state, node) {
	if (
		state.environment === null ||
		node.typeAnnotation === null ||
		node.parent.type === "TSTypeLiteral"
	)
		return;
	const unsafe = classifyUnsafeDictionaryValue(
		node.typeAnnotation.typeAnnotation,
		state.environment,
	);
	if (unsafe !== null) reportUnsafe(context, node, unsafe.unsafeValue);
}

/** Disallow object-dictionary contracts whose direct value type is an unsafe escape hatch. */
export const noUnsafeDictionaryTypeRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow object-dictionary contracts whose direct value type is unknown, any, object, {}, or a union/alias containing one of those escape hatches.",
		},
		messages: {
			unsafeDictionary:
				"This dictionary's {{value}} value type gives callers no concrete value contract. Use an owner/schema-derived value type; parse external payloads before insertion.",
		},
	},
	createOnce(context) {
		const state = { environment: null };

		return {
			Program(node) {
				state.environment = createTypeEnvironment(node);
			},
			TSTypeReference: (node) => reportIfUnsafe(context, state, node),
			TSTypeLiteral: (node) => reportIfUnsafe(context, state, node),
			TSMappedType: (node) => reportIfUnsafe(context, state, node),
			TSIndexSignature: (node) => reportIndexSignature(context, state, node),
		};
	},
};
