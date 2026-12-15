export function resolveVariable(sourceCode, identifier) {
	const scope = sourceCode.getScope(identifier);
	return scope.references.find((ref) => ref.identifier === identifier)?.resolved ?? null;
}
