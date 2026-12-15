const moduleMockMethods = new Set(["doMock", "mock", "unstable_mockModule"]);

function resolveVariable(sourceCode, identifier) {
	let scope = sourceCode.getScope(identifier);
	while (scope !== null) {
		const variable = scope.set.get(identifier.name);
		if (variable !== undefined) return variable;
		scope = scope.upper;
	}
	return null;
}

function importedName(node) {
	if (node.type !== "ImportSpecifier") return null;
	return node.imported.type === "Identifier" ? node.imported.name : node.imported.value;
}

const FRAMEWORK_IMPORTS = new Map([
	["vitest", "vi"],
	["vite-plus/test", "vi"],
	["@jest/globals", "jest"],
]);

const FRAMEWORK_NAMES = new Set(FRAMEWORK_IMPORTS.values());

function isFrameworkName(name) {
	return FRAMEWORK_NAMES.has(name);
}

function isFrameworkImport(definition) {
	if (definition.type !== "ImportBinding" || definition.parent?.type !== "ImportDeclaration") {
		return false;
	}
	return FRAMEWORK_IMPORTS.get(definition.parent.source.value) === importedName(definition.node);
}

function isTestFrameworkObject(sourceCode, expression) {
	if (expression.type !== "Identifier") return false;
	const hasFrameworkName = isFrameworkName(expression.name);
	if (hasFrameworkName && sourceCode.isGlobalReference(expression)) return true;

	const variable = resolveVariable(sourceCode, expression);
	if (variable === null || variable.defs.length === 0) return hasFrameworkName;
	return variable.defs.some(isFrameworkImport);
}

function accessedName({ property, computed }) {
	if (computed) {
		return property.type === "Literal" && typeof property.value === "string"
			? property.value
			: null;
	}
	return property.type === "Identifier" ? property.name : null;
}

function moduleMockCall(sourceCode, callee) {
	if (!("property" in callee) || !("object" in callee) || !("computed" in callee)) return false;
	if (!isTestFrameworkObject(sourceCode, callee.object)) return false;
	const method = accessedName(callee);
	return method !== null && moduleMockMethods.has(method);
}

/** Ban test framework module mocking in favor of real dependency seams. */
export const noModuleMockingRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow Vitest and Jest module mocking; tests must replace dependencies through real interfaces.",
		},
		messages: {
			moduleMock:
				"Replace module mocking with dependency injection through a real interface, service layer, or faithful test implementation.",
		},
	},
	createOnce(context) {
		return {
			CallExpression(node) {
				if (node.callee.type === "Super" || node.callee.type === "V8IntrinsicExpression") return;
				if (moduleMockCall(context.sourceCode, node.callee)) {
					context.report({ node, messageId: "moduleMock" });
				}
			},
		};
	},
};
