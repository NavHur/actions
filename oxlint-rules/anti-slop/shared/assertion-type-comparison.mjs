function unwrapTypeParentheses(type) {
	let current = type;
	while (current.type === "TSParenthesizedType") current = current.typeAnnotation;
	return current;
}

function typeReferenceName(type) {
	return type.typeName.type === "Identifier" ? type.typeName.name : null;
}

function isUnknownOrAnyType(type) {
	const unwrapped = unwrapTypeParentheses(type);
	return unwrapped.type === "TSUnknownKeyword" || unwrapped.type === "TSAnyKeyword";
}

function isBroadRecordKeyType(type) {
	const unwrapped = unwrapTypeParentheses(type);
	if (
		unwrapped.type === "TSStringKeyword" ||
		unwrapped.type === "TSNumberKeyword" ||
		unwrapped.type === "TSSymbolKeyword"
	) {
		return true;
	}
	if (unwrapped.type === "TSUnionType") return unwrapped.types.every(isBroadRecordKeyType);
	return unwrapped.type === "TSTypeReference" && typeReferenceName(unwrapped) === "PropertyKey";
}

function typeArguments(type) {
	return type.typeArguments?.params ?? [];
}

function isBroadRecordReference(type) {
	const name = typeReferenceName(type);
	const parameters = typeArguments(type);
	if (name === "Readonly") {
		const [inner] = parameters;
		return inner !== undefined && isBroadRecordType(inner);
	}
	const [key, value] = parameters;
	return (
		name === "Record" &&
		parameters.length === 2 &&
		key !== undefined &&
		value !== undefined &&
		isBroadRecordKeyType(key) &&
		isUnknownOrAnyType(value)
	);
}

function soleIndexSignature(type) {
	if (type.type !== "TSTypeLiteral" || type.members.length !== 1) return null;
	const [member] = type.members;
	return member?.type === "TSIndexSignature" && member.parameters.length === 1 ? member : null;
}

function isBroadRecordLiteral(type) {
	const signature = soleIndexSignature(type);
	const parameter = signature?.parameters[0];
	return (
		signature !== null &&
		parameter !== undefined &&
		isBroadRecordKeyType(parameter.typeAnnotation.typeAnnotation) &&
		isUnknownOrAnyType(signature.typeAnnotation.typeAnnotation)
	);
}

function isBroadRecordType(type) {
	const unwrapped = unwrapTypeParentheses(type);
	return unwrapped.type === "TSTypeReference"
		? isBroadRecordReference(unwrapped)
		: isBroadRecordLiteral(unwrapped);
}

export function broadTypeKind(type) {
	const unwrapped = unwrapTypeParentheses(type);
	if (unwrapped.type === "TSUnknownKeyword" || unwrapped.type === "TSAnyKeyword") return "top";
	if (unwrapped.type === "TSObjectKeyword") return "object";
	return isBroadRecordType(unwrapped) ? "record" : null;
}

function normalizedTypeText(sourceText, type) {
	return sourceText.slice(type.start, type.end).replaceAll(/\s+/gu, "");
}

function typesHaveSameSyntax(sourceText, left, right) {
	return (
		left !== null &&
		normalizedTypeText(sourceText, unwrapTypeParentheses(left)) ===
			normalizedTypeText(sourceText, unwrapTypeParentheses(right))
	);
}

function isDefinitelyObjectType(type) {
	const unwrapped = unwrapTypeParentheses(type);
	switch (unwrapped.type) {
		case "TSArrayType":
		case "TSConstructorType":
		case "TSFunctionType":
		case "TSMappedType":
		case "TSObjectKeyword":
		case "TSTupleType":
			return true;
		case "TSTypeLiteral":
			return unwrapped.members.length > 0;
		case "TSIntersectionType":
			return unwrapped.types.every(isDefinitelyObjectType);
		case "TSTypeOperator":
			return unwrapped.operator === "readonly" && isDefinitelyObjectType(unwrapped.typeAnnotation);
		default:
			return false;
	}
}

function isDefinitelyNarrowerRecordReference(type) {
	const name = typeReferenceName(type);
	const parameters = typeArguments(type);
	if (name === "Readonly") {
		const [inner] = parameters;
		return inner !== undefined && isDefinitelyNarrowerRecordType(inner);
	}
	const [, value] = parameters;
	return (
		name === "Record" &&
		parameters.length === 2 &&
		value !== undefined &&
		!isUnknownOrAnyType(value)
	);
}

function isDefinitelyNarrowerRecordType(type) {
	const unwrapped = unwrapTypeParentheses(type);
	switch (unwrapped.type) {
		case "TSTypeLiteral":
			return unwrapped.members.some((member) => member.type !== "TSIndexSignature");
		case "TSTypeReference":
			return isDefinitelyNarrowerRecordReference(unwrapped);
		default:
			return false;
	}
}

export function assertionIsNarrower(sourceText, broadKind, originalType, assertedType) {
	if (broadTypeKind(assertedType) !== null) return false;
	if (broadKind === "top") return true;
	if (typesHaveSameSyntax(sourceText, originalType, assertedType)) return true;
	if (broadKind === "object") return isDefinitelyObjectType(assertedType);
	return isDefinitelyNarrowerRecordType(assertedType);
}
