import { plainAlias, referencedAliasName, topLevelAliasesByName } from "../shared/type-aliases.mjs";

function resolvesToUnknown(type, aliases, visited) {
	if (type.type === "TSUnknownKeyword") return true;
	if (type.type === "TSParenthesizedType") {
		return resolvesToUnknown(type.typeAnnotation, aliases, visited);
	}
	const name = referencedAliasName(type);
	if (name === null || visited.has(name)) return false;
	const alias = plainAlias(aliases, name);
	return (
		alias !== null && resolvesToUnknown(alias.typeAnnotation, aliases, new Set(visited).add(name))
	);
}

function reportUnknownAliases(context, aliases) {
	for (const alias of aliases.values()) {
		const name = referencedAliasName(alias.typeAnnotation);
		if (alias.typeParameters?.params.some((param) => param.name.name === name)) continue;
		if (!resolvesToUnknown(alias.typeAnnotation, aliases, new Set([alias.id.name]))) continue;
		context.report({
			node: alias.id,
			messageId: "unknownAlias",
			data: { alias: alias.id.name },
		});
	}
}

/** Ban named aliases that merely conceal TypeScript's unknown top type. */
export const noUnknownTypeAliasesRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow type aliases whose resolved type is unknown; unknown must remain visible at an allowed boundary.",
		},
		messages: {
			unknownAlias:
				"Type alias `{{alias}}` hides `unknown`. Keep `unknown` explicit at the parsing boundary or on an allowed `cause` field; otherwise use the parsed owner type.",
		},
	},
	createOnce(context) {
		return {
			Program(node) {
				reportUnknownAliases(context, topLevelAliasesByName(node));
			},
		};
	},
};
