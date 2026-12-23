// Rejects the ES2023 methods that copy an array, which Firefox 114 and Chrome 107 to 109 lack.
// `with` stays out: without types, the name also matches unrelated APIs such as Temporal's.

import { staticName } from './static-name.mjs';

const HINTS = new Map([
  ['toSorted', 'Use `[...items].sort()`.'],
  ['toReversed', 'Use `[...items].reverse()`.'],
  ['toSpliced', 'Copy with `const copy = [...items]`, call `copy.splice(...)`, then use `copy`.'],
]);

function isAssignmentTarget(node) {
  const { parent } = node;
  switch (parent.type) {
    case 'AssignmentExpression':
      return parent.left === node && ['=', '??=', '||=', '&&='].includes(parent.operator);
    case 'AssignmentPattern':
      return parent.left === node;
    case 'Property':
      return parent.parent.type === 'ObjectPattern' && parent.value === node;
    case 'ArrayPattern':
    case 'RestElement':
      return true;
    default:
      return false;
  }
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
      const hint = HINTS.get(name);
      if (!hint) return;
      context.report({
        node,
        message: `\`${name}\` is missing from Firefox 114 and Chrome 107 to 109, and no polyfill is added. ${hint}`,
      });
    }
    return {
      MemberExpression(node) {
        if (isAssignmentTarget(node)) return;
        check(node, node.property, node.computed);
      },
      'ObjectPattern > Property'(node) {
        check(node, node.key, node.computed);
      },
    };
  },
};
