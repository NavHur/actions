import { parameterAnnotation, parameterVisitors } from "../shared/parameters.mjs";

function parameterName(parameter, sourceText) {
	if (parameter.type === "TSParameterProperty") {
		return parameterName(parameter.parameter, sourceText);
	}
	if (parameter.type === "AssignmentPattern") {
		return parameterName(parameter.left, sourceText);
	}
	if (parameter.type === "RestElement") {
		return parameterName(parameter.argument, sourceText);
	}
	return parameter.type === "Identifier"
		? parameter.name
		: sourceText.replace(/\s*:\s*unknown\s*$/u, "");
}

function reportUnknownParameter(context, parameter) {
	const annotation = parameterAnnotation(parameter);
	if (annotation?.typeAnnotation.type !== "TSUnknownKeyword") return;
	const name = parameterName(parameter, context.sourceCode.getText(parameter));
	if (name === "cause") return;
	context.report({
		node: annotation.typeAnnotation,
		messageId: "unknownParameter",
		data: { parameter: name },
	});
}

/** Disallow unknown inputs except explicitly named error-cause enrichment. */
export const noUnknownParametersRule = {
	meta: {
		type: "problem",
		docs: {
			description:
				"Disallow explicitly unknown function parameters except `cause`; decode unknown input at its I/O boundary instead.",
		},
		messages: {
			unknownParameter:
				"Parameter `{{parameter}}` leaves input unparsed. Accept a named domain type; run the expected schema or parser at the I/O boundary before calling this function.",
		},
	},
	createOnce(context) {
		return parameterVisitors((node) => {
			for (const parameter of node.params) reportUnknownParameter(context, parameter);
		});
	},
};
