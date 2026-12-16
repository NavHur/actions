// Rejects `.replace`/`.replaceAll` calls that double single quotes, the hand-rolled SQL literal escape.
// Shell quoting (`'\\''`) and other escapes pass.

const ESCAPE_METHODS = new Set(['replace', 'replaceAll']);

function staticText(node) {
  if (node?.type === 'Literal') return node.value;
  if (node?.type === 'TemplateLiteral' && node.expressions.length === 0) {
    return node.quasis[0].value.cooked;
  }
  return undefined;
}

function calledMethod(callee) {
  if (callee.type !== 'MemberExpression') return undefined;
  return callee.computed ? staticText(callee.property) : callee.property.name;
}

/** The string `'` or the regex `/'/` or `/\'/`, with any flags. */
function isSingleQuote(node) {
  const pattern = node?.regex?.pattern;
  return staticText(node) === "'" || pattern === "'" || pattern === "\\'";
}

function message(helper) {
  const fix = helper === undefined ? 'one shared SQL literal helper' : helper;
  return `Hand-rolled SQL quote escaping. Use ${fix}.`;
}

export const noHandRolledSqlEscape = {
  meta: {
    type: 'problem',
    docs: { description: 'Reject hand-rolled SQL quote escaping; use one shared helper.' },
    schema: [
      {
        type: 'object',
        properties: { helper: { type: 'string', minLength: 1 } },
        additionalProperties: false,
      },
    ],
  },
  create(context) {
    const text = message(context.options[0]?.helper);
    return {
      CallExpression(node) {
        const [pattern, replacement] = node.arguments;
        if (
          ESCAPE_METHODS.has(calledMethod(node.callee)) &&
          isSingleQuote(pattern) &&
          staticText(replacement) === "''"
        ) {
          context.report({ node, message: text });
        }
      },
    };
  },
};
