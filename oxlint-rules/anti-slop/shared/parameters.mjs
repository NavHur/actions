export function parameterAnnotation(parameter) {
	if (parameter.type === "TSParameterProperty") {
		return parameterAnnotation(parameter.parameter);
	}
	if (parameter.type === "RestElement") {
		return parameter.typeAnnotation ?? parameterAnnotation(parameter.argument);
	}
	if (parameter.type === "AssignmentPattern") {
		return parameter.typeAnnotation ?? parameter.left.typeAnnotation;
	}
	return parameter.typeAnnotation;
}

export function parameterVisitors(check) {
	return {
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
}
