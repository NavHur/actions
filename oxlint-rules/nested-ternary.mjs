// Reports conditionals nested anywhere inside another, up to the nearest function unless
// `acrossFunctions` is set. The built-in rule checks only direct consequent/alternate positions.
const FUNCTIONS = new Set(["FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression"]);

function insideConditional(node, stopsAt) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (stopsAt(parent)) return false;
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
    const stopsAt = context.options[0]?.acrossFunctions
      ? () => false
      : (node) => FUNCTIONS.has(node.type);
    return {
      ConditionalExpression(node) {
        if (!insideConditional(node, stopsAt)) return;
        context.report({ node, message: "Nested conditional expression; use if/else or a named helper." });
      },
    };
  },
};

export default { meta: { name: "nested-conditional" }, rules: { "no-nested-ternary": noNestedTernary } };
