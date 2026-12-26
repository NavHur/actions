// Stands in for unicorn/no-array-sort and no-array-reverse in browser code: it asks for a spread
// copy instead of `toSorted`, and accepts that copy.

import { unwrap } from '../function-identity.mjs';
import { staticName } from './static-name.mjs';

// Each method and the most arguments its array form takes.
const MUTATORS = new Map([
  ['reverse', 0],
  ['sort', 1],
]);

function mutator({ callee, arguments: args }) {
  callee = unwrap(callee);
  if (callee.type !== 'MemberExpression') return undefined;
  const name = staticName(callee.property, callee.computed);
  return args.length <= MUTATORS.get(name) ? { name, callee } : undefined;
}

// `[...items]`, or a sort or reverse of one, which returns the same copy.
function isOwnCopy(node) {
  node = unwrap(node);
  if (node.type === 'ArrayExpression') {
    return node.elements.some((element) => element?.type === 'SpreadElement');
  }
  if (node.type !== 'CallExpression') return false;
  const call = mutator(node);
  return call !== undefined && isOwnCopy(call.callee.object);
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
        const call = mutator(node);
        if (!call || isStatement(node) || isOwnCopy(call.callee.object)) return;
        const { name, callee } = call;
        context.report({
          node: callee.property,
          message:
            `\`${name}()\` changes the array it is called on. Copy it first: \`[...items].${name}()\`. If the array ` +
            `is already new, such as the result of \`split()\` or \`filter()\`, name it and call \`${name}()\` as its ` +
            `own statement: \`const parts = text.split(','); parts.${name}();\`.`,
        });
      },
    };
  },
};
