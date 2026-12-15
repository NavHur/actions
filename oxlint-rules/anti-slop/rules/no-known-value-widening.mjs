import { isKnownEvidenceExpression } from "../shared/known-evidence.mjs";
import { createTypeEnvironment } from "../shared/type-environment.mjs";
import { classifyWideningTarget } from "../shared/widening-target.mjs";

function unwrapExpression(expression) {
	let current = expression;
	while (
		current.type === "ParenthesizedExpression" ||
		current.type === "TSAsExpression" ||
		current.type === "TSSatisfiesExpression" ||
		current.type === "TSTypeAssertion" ||
		current.type === "TSNonNullExpression"
	) {
		current = current.expression;
	}
	return current;
}

function resolveVariable(sourceCode, identifier) {
	let scope = sourceCode.getScope(identifier);
	while (scope !== null) {
		const variable = scope.set.get(identifier.name);
		if (variable !== undefined) return variable;
		scope = scope.upper;
	}
	return null;
}

function variableDeclarator(variable) {
	if (variable.defs.length !== 1) return null;
	const [definition] = variable.defs;
	return definition?.type === "Variable" && definition.node.type === "VariableDeclarator"
		? definition.node
		: null;
}

function isStableConstVariable(variable, declarator) {
	return (
		declarator.parent.type === "VariableDeclaration" &&
		declarator.parent.kind === "const" &&
		variable.references.every((reference) => reference.init || !reference.isWrite())
	);
}

function stableConstInitializer(variable) {
	const declarator = variableDeclarator(variable);
	if (
		declarator === null ||
		declarator.init === null ||
		!isStableConstVariable(variable, declarator)
	) {
		return null;
	}
	return declarator.init;
}

function hasKnownEvidence(sourceCode, expression, visitedVariables = new Set()) {
	if (isKnownEvidenceExpression(expression)) return true;
	const unwrapped = unwrapExpression(expression);
	if (unwrapped.type !== "Identifier") return false;
	const variable = resolveVariable(sourceCode, unwrapped);
	if (variable === null || visitedVariables.has(variable)) return false;
	const initializer = stableConstInitializer(variable);
	if (initializer === null) return false;
	visitedVariables.add(variable);
	return hasKnownEvidence(sourceCode, initializer, visitedVariables);
}

function annotationTarget(annotation, environment) {
	return annotation === null || annotation === undefined
		? null
		: classifyWideningTarget(annotation.typeAnnotation, environment);
}

function enclosingFunction(node) {
	let current = node.parent;
	while (current !== null && current.type !== "Program") {
		if (
			current.type === "ArrowFunctionExpression" ||
			current.type === "FunctionDeclaration" ||
			current.type === "FunctionExpression"
		) {
			return current;
		}
		current = current.parent;
	}
	return null;
}

function sourceKeyName(sourceCode, key) {
	if (key.type === "Identifier" || key.type === "PrivateIdentifier") return key.name;
	if (key.type === "Literal") return String(key.value);
	return sourceCode.getText(key);
}

function functionName(sourceCode, owner) {
	if (owner === null) return "anonymous function";
	if (owner.id !== null) return owner.id.name;
	const parent = owner.parent;
	if (parent.type === "VariableDeclarator" && parent.id.type === "Identifier")
		return parent.id.name;
	if (parent.type === "MethodDefinition") return sourceKeyName(sourceCode, parent.key);
	return "anonymous function";
}

function isEmptyObjectExpression(expression) {
	const unwrapped = unwrapExpression(expression);
	return unwrapped.type === "ObjectExpression" && unwrapped.properties.length === 0;
}

function isDictionaryAccumulatorTarget(destination) {
	return destination.kind === "open dictionary" || destination.kind === "generic container";
}

function hasParentAssertion(node) {
	return node.parent?.type === "TSAsExpression" || node.parent?.type === "TSTypeAssertion";
}

function reportFlow(context, expression, destination, subject) {
	if (destination === null) return;
	if (isDictionaryAccumulatorTarget(destination) && isEmptyObjectExpression(expression)) return;
	if (!hasKnownEvidence(context.sourceCode, expression)) return;
	context.report({
		node: expression,
		messageId: "widening",
		data: { subject, target: destination.kind },
	});
}

function targetFromAnnotation(state, annotation) {
	return state.environment === null ? null : annotationTarget(annotation, state.environment);
}

function checkDeclarator(context, state, node) {
	if (node.init === null || node.id.type !== "Identifier") return;
	reportFlow(
		context,
		node.init,
		targetFromAnnotation(state, node.id.typeAnnotation),
		`binding \`${node.id.name}\``,
	);
}

function checkProperty(context, state, node) {
	if (node.value === null) return;
	reportFlow(
		context,
		node.value,
		targetFromAnnotation(state, node.typeAnnotation),
		`property \`${sourceKeyName(context.sourceCode, node.key)}\``,
	);
}

function checkAssignment(context, state, node) {
	if (node.operator !== "=" || node.left.type !== "Identifier") return;
	const variable = resolveVariable(context.sourceCode, node.left);
	if (variable === null) return;
	const declarator = variableDeclarator(variable);
	if (declarator === null || declarator.id.type !== "Identifier") return;
	reportFlow(
		context,
		node.right,
		targetFromAnnotation(state, declarator.id.typeAnnotation),
		`binding \`${declarator.id.name}\``,
	);
}

function checkReturn(context, state, node) {
	if (node.argument === null) return;
	const owner = enclosingFunction(node);
	reportFlow(
		context,
		node.argument,
		targetFromAnnotation(state, owner?.returnType),
		`return value of \`${functionName(context.sourceCode, owner)}\``,
	);
}

function checkArrowBody(context, state, node) {
	if (node.body.type === "BlockStatement") return;
	reportFlow(
		context,
		node.body,
		targetFromAnnotation(state, node.returnType),
		`return value of \`${functionName(context.sourceCode, node)}\``,
	);
}

function checkAssertion(context, state, node) {
	if (state.environment === null || hasParentAssertion(node)) return;
	reportFlow(
		context,
		node.expression,
		classifyWideningTarget(node.typeAnnotation, state.environment),
		"assertion",
	);
}

/** Detect sound syntactic cases where a known value is explicitly widened and loses evidence. */
export const noKnownValueWideningRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow syntactically established values from flowing into explicitly broad or anonymous target types that discard useful evidence.",
		},
		messages: {
			widening:
				"The explicit {{target}} type on {{subject}} discards known type evidence. Keep inference, validate with `satisfies`, or use a named owner contract.",
		},
	},
	createOnce(context) {
		const state = { environment: null };

		return {
			Program(node) {
				state.environment = createTypeEnvironment(node);
			},
			VariableDeclarator: (node) => checkDeclarator(context, state, node),
			PropertyDefinition: (node) => checkProperty(context, state, node),
			AccessorProperty: (node) => checkProperty(context, state, node),
			AssignmentExpression: (node) => checkAssignment(context, state, node),
			ReturnStatement: (node) => checkReturn(context, state, node),
			ArrowFunctionExpression: (node) => checkArrowBody(context, state, node),
			TSAsExpression: (node) => checkAssertion(context, state, node),
			TSTypeAssertion: (node) => checkAssertion(context, state, node),
		};
	},
};
