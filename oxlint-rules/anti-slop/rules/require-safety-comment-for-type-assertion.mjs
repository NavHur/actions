const commentOwnerKinds = new Set([
	"ExpressionStatement",
	"PropertyDefinition",
	"ReturnStatement",
	"ThrowStatement",
	"VariableDeclaration",
]);

function isConstAssertion(node) {
	return (
		node.typeAnnotation.type === "TSTypeReference" &&
		node.typeAnnotation.typeName.type === "Identifier" &&
		node.typeAnnotation.typeName.name === "const"
	);
}

function hasSafetyCommentBefore(sourceCode, current, assertion) {
	return sourceCode
		.getCommentsBefore(current)
		.some((comment) => comment.end <= assertion.start && /\bSAFETY\s*:/u.test(comment.value));
}

/** The next node to search for a comment, or null once the comment owner or the program is reached. */
function enclosingCommentCandidate(node) {
	if (commentOwnerKinds.has(node.type)) return null;
	const { parent } = node;
	return parent === null || parent.type === "Program" ? null : parent;
}

function hasSafetyComment(sourceCode, node) {
	let current = node;
	while (current !== null) {
		if (hasSafetyCommentBefore(sourceCode, current, node)) return true;
		current = enclosingCommentCandidate(current);
	}
	return false;
}

/** Require every non-const type assertion to state the invariant TypeScript cannot express. */
export const requireSafetyCommentForTypeAssertionRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Require a nearby SAFETY comment for every TypeScript type assertion except const assertions.",
		},
		messages: {
			missingSafetyComment:
				"This type assertion has no `SAFETY:` justification. State the checked invariant immediately before the assertion or its containing statement.",
		},
	},
	createOnce(context) {
		const checkAssertion = (node) => {
			if (isConstAssertion(node) || hasSafetyComment(context.sourceCode, node)) return;
			context.report({ node, messageId: "missingSafetyComment" });
		};

		return {
			TSAsExpression: checkAssertion,
			TSTypeAssertion: checkAssertion,
		};
	},
};
