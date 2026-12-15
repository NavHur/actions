// Reports conditionals nested anywhere inside another, up to the nearest function unless
// `acrossFunctions` is set. The built-in rule checks only direct consequent/alternate positions.
const FUNCTIONS = new Set(["FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression"]);

function insideConditional(node, acrossFunctions) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (!acrossFunctions && FUNCTIONS.has(parent.type)) return false;
    if (parent.type === "ConditionalExpression") return true;
  }
  return false;
}

const noNestedTernary = {
  meta: {
    type: "suggestion",
    docs: { description: "Disallow a conditional expression inside another, up to the nearest function." },
    schema: [
      { type: "object", properties: { acrossFunctions: { type: "boolean" } }, additionalProperties: false },
    ],
  },
  create(context) {
    const acrossFunctions = context.options[0]?.acrossFunctions ?? false;
    return {
      ConditionalExpression(node) {
        if (!insideConditional(node, acrossFunctions)) return;
        context.report({ node, message: "Nested conditional expression; use if/else or a named helper." });
      },
    };
  },
};

export default { meta: { name: "nested-conditional" }, rules: { "no-nested-ternary": noNestedTernary } };
