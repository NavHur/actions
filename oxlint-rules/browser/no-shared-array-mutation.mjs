// Stands in for unicorn/no-array-sort and no-array-reverse in browser code: it asks for a spread
// copy instead of `toSorted`, and accepts that copy.

// Each method and the most arguments its array form takes.
const MUTATORS = new Map([
  ['reverse', 0],
  ['sort', 1],
]);

function mutatorName({ callee, arguments: args }) {
  if (callee.type !== 'MemberExpression' || callee.computed) return undefined;
  const { name } = callee.property;
  return args.length <= MUTATORS.get(name) ? name : undefined;
}

// `[...items]`, or a sort or reverse of one, which returns the same copy.
function isOwnCopy(node) {
  if (node.type === 'ArrayExpression') {
    return node.elements.length === 1 && node.elements[0]?.type === 'SpreadElement';
  }
  if (node.type !== 'CallExpression') return false;
  return mutatorName(node) !== undefined && isOwnCopy(node.callee.object);
}

// A call whose result is dropped sorts in place on purpose.
function isStatement(node) {
  const parent = node.parent.type === 'ChainExpression' ? node.parent.parent : node.parent;
  return parent.type === 'ExpressionStatement';
}

export const noSharedArrayMutation = {
  meta: {
    type: 'problem',
    docs: { description: 'Reject using the result of sorting or reversing an array in place.' },
    schema: [],
  },
  create(context) {
    return {
      CallExpression(node) {
        const name = mutatorName(node);
        if (name === undefined || isStatement(node) || isOwnCopy(node.callee.object)) return;
        context.report({
          node: node.callee.property,
          message: `\`${name}()\` changes the array it is called on. Copy it first: \`[...items].${name}()\`.`,
        });
      },
    };
  },
};
