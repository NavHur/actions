// Design rules for React JSX: native semantics, Tailwind type scale, dialog nesting, few static options.

import { nativeSemanticsRule } from './native-semantics.mjs';

// Arbitrary Tailwind font sizes like text-[10px] or text-[0.8rem].
const ARBITRARY_TEXT = /(?:^|[\s"'`:!(])text-\[([0-9]*\.?[0-9]+)(px|rem)\]/g;

function checkStringForTextSize(context, node, value) {
  ARBITRARY_TEXT.lastIndex = 0;
  for (const match of value.matchAll(ARBITRARY_TEXT)) {
    context.report({
      node,
      message:
        `Arbitrary font size text-[${match[1]}${match[2]}]. ` +
        'Use a Tailwind type scale class such as `text-sm` or `text-base`.',
    });
  }
}

/** A quoted literal; numbers, booleans, null, and regexes have no quote in `raw`. */
function isStringLiteral(node) {
  return /^["']/.test(node.raw ?? '');
}

function stringRule(check) {
  return {
    create(context) {
      return {
        Literal(node) {
          if (isStringLiteral(node)) check(context, node, node.value);
        },
        TemplateLiteral(node) {
          for (const quasi of node.quasis) {
            check(context, quasi, quasi.value.raw ?? '');
          }
        },
      };
    },
  };
}

/** The JSX element name as written: `dialog`, `Dialog.Popup`, `ProjectDialog`. */
function elementName(opening) {
  const name = opening.name;
  if (name.type === 'JSXIdentifier') return name.name;
  if (name.type === 'JSXMemberExpression') {
    return `${elementName({ name: name.object })}.${name.property.name}`;
  }
  return '';
}

// The layer a dialog's content lives in: nothing that opens a dialog belongs inside one.
const DIALOG_BOUNDARY = /^(?:dialog|(?:Alert)?Dialog\.Popup|\w+Dialog)$/;
// What opens a dialog: the element, a Base UI root, or a component named for one.
const OPENS_DIALOG = /^(?:dialog|(?:Alert)?Dialog\.Root|\w+Dialog)$/;

function enclosingDialog(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (parent.type !== 'JSXElement') continue;
    const name = elementName(parent.openingElement);
    if (DIALOG_BOUNDARY.test(name)) return name;
  }
  return null;
}

const noNestedDialogRule = {
  create(context) {
    return {
      JSXElement(node) {
        const name = elementName(node.openingElement);
        if (!OPENS_DIALOG.test(name)) return;
        const outer = enclosingDialog(node);
        if (!outer) return;
        context.report({
          node: node.openingElement,
          message:
            `<${name}> opens inside <${outer}>. Never a dialog inside a dialog: ` +
            'Close the first dialog, or make the second step part of the same dialog.',
        });
      },
    };
  },
};

function isBlankOrComment(child) {
  if (child.type === 'JSXText') return child.value.trim() === '';
  if (child.type !== 'JSXExpressionContainer') return false;
  const expression = child.expression;
  if (expression.type === 'JSXEmptyExpression') return true;
  return isStringLiteral(expression) && expression.value.trim() === '';
}

function isStaticOption(child) {
  return (
    child.type === 'JSXElement' &&
    elementName(child.openingElement) === 'option' &&
    !child.children.some(
      (grandchild) => grandchild.type === 'JSXExpressionContainer',
    )
  );
}

function checkSelect(context, node) {
  if (elementName(node.openingElement) !== 'select') return;
  const children = node.children.filter((child) => !isBlankOrComment(child));
  if (children.length < 2 || children.length > 3) return;
  const allStaticOptions = children.every(isStaticOption);
  if (!allStaticOptions) return;
  context.report({
    node: node.openingElement,
    message:
      `A <select> with ${children.length} static options. Use radios, not a select, when there are 2 or 3 static options: ` +
      'Keep every choice visible.',
  });
}

const preferRadioRule = {
  create(context) {
    return {
      JSXElement(node) {
        checkSelect(context, node);
      },
    };
  },
};

const plugin = {
  meta: { name: 'design' },
  rules: {
    'native-semantics': nativeSemanticsRule,
    'no-arbitrary-text-size': stringRule(checkStringForTextSize),
    'no-nested-dialog': noNestedDialogRule,
    'prefer-radio-for-few-static-options': preferRadioRule,
  },
};

export default plugin;
