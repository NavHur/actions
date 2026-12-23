// Rejects the ES2023 methods that copy an array, which Firefox 114 and Chrome 107 to 109 lack.
// `with` stays out: without types, the name also matches unrelated APIs such as Temporal's.

const METHODS = new Set(['toReversed', 'toSorted', 'toSpliced']);

function staticName(key, computed) {
  if (!computed) return key.name;
  if (key.type === 'TemplateLiteral' && key.expressions.length === 0) return key.quasis[0].value.cooked;
  return key.value;
}

export const noEs2023ArrayMethods = {
  meta: {
    type: 'problem',
    docs: { description: 'Reject array methods that browsers in the build target lack.' },
    schema: [],
  },
  create(context) {
    function check(node, key, computed) {
      const name = staticName(key, computed);
      if (!METHODS.has(name)) return;
      context.report({
        node,
        message: `\`${name}\` is missing from Firefox 114 and Chrome 109, and no polyfill is added. Copy the array first, as in \`[...items].sort()\`.`,
      });
    }
    return {
      MemberExpression(node) {
        check(node, node.property, node.computed);
      },
      'ObjectPattern > Property'(node) {
        check(node, node.key, node.computed);
      },
    };
  },
};
