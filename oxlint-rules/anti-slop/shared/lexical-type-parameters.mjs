function isNode(value) {
	return (
		typeof value === "object" && value !== null && "type" in value && typeof value.type === "string"
	);
}

function childNodes(node, visitorKeys) {
	const record = node;
	return (visitorKeys[node.type] ?? []).flatMap((key) => {
		const value = record[key];
		if (isNode(value)) return [value];
		return Array.isArray(value) ? value.filter(isNode) : [];
	});
}

function collectInferTypeParameterNames(node, visitorKeys, names) {
	if (node.type === "TSInferType") names.add(node.typeParameter.name.name);
	for (const child of childNodes(node, visitorKeys)) {
		collectInferTypeParameterNames(child, visitorKeys, names);
	}
}

function addDeclaredTypeParameters(node, names) {
	if (!("typeParameters" in node)) return;
	for (const parameter of node.typeParameters?.params ?? []) {
		names.add(parameter.name.name);
	}
}

function addMappedTypeKey(current, descendant, names) {
	if (current.type !== "TSMappedType") return;
	if (descendant === current.nameType || descendant === current.typeAnnotation) {
		names.add(current.key.name);
	}
}

function addConditionalInferNames(current, descendant, visitorKeys, names) {
	if (current.type === "TSConditionalType" && descendant === current.trueType) {
		collectInferTypeParameterNames(current.extendsType, visitorKeys, names);
	}
}

/** Collect type binders that are in scope at a node and can shadow module aliases. */
export function lexicalTypeParameterNames(node, visitorKeys) {
	const names = new Set();
	let descendant = node;
	let current = node;
	while (current !== null && current.type !== "Program") {
		addDeclaredTypeParameters(current, names);
		addMappedTypeKey(current, descendant, names);
		addConditionalInferNames(current, descendant, visitorKeys, names);
		descendant = current;
		current = current.parent;
	}
	return names;
}
