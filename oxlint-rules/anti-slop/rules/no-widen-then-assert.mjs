import { assertionIsNarrower, broadTypeKind } from "../shared/assertion-type-comparison.mjs";

const functionBoundaryTypes = new Set([
	"ArrowFunctionExpression",
	"FunctionDeclaration",
	"FunctionExpression",
	"TSDeclareFunction",
	"TSEmptyBodyFunctionExpression",
]);

function unwrapExpressionParentheses(expression) {
	let current = expression;
	while (current.type === "ParenthesizedExpression") current = current.expression;
	return current;
}

function assertedExpression(node) {
	return unwrapExpressionParentheses(node.expression);
}

function assertionFromExpression(expression) {
	const unwrapped = unwrapExpressionParentheses(expression);
	return unwrapped.type === "TSAsExpression" || unwrapped.type === "TSTypeAssertion"
		? unwrapped
		: null;
}

function functionBoundary(node) {
	let current = node.parent;
	while (current !== null && current.type !== "Program") {
		if (functionBoundaryTypes.has(current.type)) return current;
		current = current.parent;
	}
	return null;
}

function resolvedVariableForIdentifier(scopes, identifier) {
	for (const scope of scopes) {
		const reference = scope.references.find(
			(candidate) =>
				candidate.identifier.start === identifier.start &&
				candidate.identifier.end === identifier.end,
		);
		if (reference !== undefined) return reference.resolved;
	}
	return null;
}

function variableDeclarator(variable) {
	for (const definition of variable.defs) {
		if (definition.type === "Variable" && definition.node.type === "VariableDeclarator") {
			return definition.node;
		}
	}
	return null;
}

/** A const with an initializer that nothing reassigns. */
function stableConst(variable) {
	const declarator = variableDeclarator(variable);
	const init = declarator?.init;
	if (declarator === null || init === null || init === undefined) return null;
	const { parent } = declarator;
	if (parent.type !== "VariableDeclaration" || parent.kind !== "const") return null;
	const isRewritten = variable.references.some(
		(reference) => reference.isWrite() && !reference.init,
	);
	return isRewritten ? null : { declarator, init };
}

const KNOWN_VALUE_EXPRESSIONS = new Set([
	"ArrayExpression",
	"ArrowFunctionExpression",
	"ClassExpression",
	"FunctionExpression",
	"Literal",
	"NewExpression",
	"ObjectExpression",
	"TemplateLiteral",
]);

const UNTYPED_EVIDENCE = { type: null };

function assertionEvidence(node) {
	return broadTypeKind(node.typeAnnotation) === null ? { type: node.typeAnnotation } : null;
}

function annotatedIdentifier(variable) {
	return variable.identifiers.find(
		(identifier) => identifier.typeAnnotation !== null && identifier.typeAnnotation !== undefined,
	);
}

function annotationEvidence(identifier, annotation, boundary) {
	if (functionBoundary(identifier) !== boundary || broadTypeKind(annotation) !== null) return null;
	return { type: annotation };
}

function identifierEvidence(identifier, scopes, boundary, visitedVariables) {
	const variable = resolvedVariableForIdentifier(scopes, identifier);
	if (variable === null || visitedVariables.has(variable)) return null;

	const annotated = annotatedIdentifier(variable);
	const annotation = annotated?.typeAnnotation?.typeAnnotation;
	if (annotated !== undefined && annotation !== undefined) {
		return annotationEvidence(annotated, annotation, boundary);
	}

	const stable = stableConst(variable);
	if (stable === null || functionBoundary(stable.declarator) !== boundary) return null;
	return knownValueEvidence(
		stable.init,
		scopes,
		boundary,
		new Set([...visitedVariables, variable]),
	);
}

function knownValueEvidence(expression, scopes, boundary, visitedVariables) {
	const unwrapped = unwrapExpressionParentheses(expression);
	if (unwrapped.type === "TSAsExpression" || unwrapped.type === "TSTypeAssertion") {
		return assertionEvidence(unwrapped);
	}
	if (KNOWN_VALUE_EXPRESSIONS.has(unwrapped.type)) return UNTYPED_EVIDENCE;
	return unwrapped.type === "Identifier"
		? identifierEvidence(unwrapped, scopes, boundary, visitedVariables)
		: null;
}

function declaredBroadKind(type) {
	return type === undefined ? null : broadTypeKind(type);
}

/** The initializer with a broad assertion peeled off, and that assertion's kind. */
function peeledInitializer(init) {
	const assertion = assertionFromExpression(init);
	const kind = assertion === null ? null : broadTypeKind(assertion.typeAnnotation);
	if (assertion === null || kind === null) return { kind: null, original: init };
	return { kind, original: assertedExpression(assertion) };
}

function widenedBinding(variable, scopes) {
	const stable = stableConst(variable);
	if (stable === null) return null;
	const { declarator, init } = stable;
	const { id } = declarator;
	if (id.type !== "Identifier") return null;

	const initializer = peeledInitializer(init);
	const broadKind = declaredBroadKind(id.typeAnnotation?.typeAnnotation) ?? initializer.kind;
	if (broadKind === null) return null;

	const boundary = functionBoundary(declarator);
	const evidence = knownValueEvidence(initializer.original, scopes, boundary, new Set([variable]));
	return evidence === null ? null : { broadKind, evidence, declaredAt: declarator.end, boundary };
}

function checkAssertion(context, state, node) {
	const expression = assertedExpression(node);
	if (expression.type !== "Identifier") return;

	const variable = resolvedVariableForIdentifier(state.scopes, expression);
	if (variable === null) return;
	const widened = widenedBinding(variable, state.scopes);
	if (
		widened === null ||
		node.start <= widened.declaredAt ||
		functionBoundary(node) !== widened.boundary ||
		!assertionIsNarrower(
			context.sourceCode.text,
			widened.broadKind,
			widened.evidence.type,
			node.typeAnnotation,
		)
	) {
		return;
	}

	context.report({
		node,
		messageId: "widenThenAssert",
		data: { name: expression.name },
	});
}

/** Detect immutable local bindings that erase a known type and are later asserted back to a narrower type. */
export const noWidenThenAssertRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow local const flows that explicitly widen a known value before asserting the widened binding to a narrower type.",
		},
		messages: {
			widenThenAssert:
				'Binding "{{name}}" discards type evidence and later recreates it with an assertion. Keep the precise type from initialization through use; parse boundary input once.',
		},
	},
	createOnce(context) {
		const state = { scopes: [] };
		const check = (node) => checkAssertion(context, state, node);

		return {
			Program() {
				state.scopes = context.sourceCode.scopeManager.scopes;
			},
			TSAsExpression: check,
			TSTypeAssertion: check,
		};
	},
};
