// Reports conditionals nested anywhere inside another, up to the nearest function.
// The built-in rule checks only direct consequent/alternate positions, not tests or deeper nests.
const FUNCTIONS = new Set(["FunctionDeclaration", "FunctionExpression", "ArrowFunctionExpression"]);

function insideConditional(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (FUNCTIONS.has(parent.type)) return false;
    if (parent.type === "ConditionalExpression") return true;
  }
  return false;
}

const noNestedTernary = {
  meta: {
    type: "suggestion",
    docs: { description: "Disallow a conditional expression inside another, up to the nearest function." },
    schema: [],
  },
  create(context) {
    return {
      ConditionalExpression(node) {
        if (!insideConditional(node)) return;
        context.report({ node, message: "Nested conditional expression; use if/else or a named helper." });
      },
    };
  },
};

export default { meta: { name: "nested-conditional" }, rules: { "no-nested-ternary": noNestedTernary } };
