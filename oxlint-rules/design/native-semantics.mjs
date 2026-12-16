// Native HTML equivalents for explicit ARIA roles: a role that has a native element should use it.
// A named listbox of options with ids and selection state is a composite widget and stays.
const NATIVE_TAGS = {
  article: ['article'],
  banner: ['header'],
  blockquote: ['blockquote'],
  button: ['button'],
  caption: ['caption'],
  cell: ['td'],
  checkbox: ['input'],
  code: ['code'],
  columnheader: ['th'],
  combobox: ['input', 'select'],
  complementary: ['aside'],
  contentinfo: ['footer'],
  definition: ['dd'],
  deletion: ['del', 's'],
  dialog: ['dialog'],
  document: ['html'],
  emphasis: ['em'],
  figure: ['figure'],
  form: ['form'],
  gridcell: ['td', 'th'],
  group: ['address', 'details', 'fieldset', 'hgroup', 'optgroup'],
  heading: ['h1', 'h2', 'h3', 'h4', 'h5', 'h6'],
  image: ['img'],
  img: ['img', 'svg'],
  insertion: ['ins'],
  link: ['a', 'area'],
  list: ['menu', 'ol', 'ul'],
  listbox: ['select', 'datalist'],
  listitem: ['li'],
  main: ['main'],
  mark: ['mark'],
  math: ['math'],
  meter: ['meter'],
  navigation: ['nav'],
  option: ['option'],
  paragraph: ['p'],
  progressbar: ['progress'],
  radio: ['input'],
  region: ['section'],
  row: ['tr'],
  rowgroup: ['tbody', 'tfoot', 'thead'],
  rowheader: ['th'],
  search: ['search'],
  searchbox: ['input'],
  separator: ['hr'],
  slider: ['input'],
  spinbutton: ['input'],
  status: ['output'],
  strong: ['strong'],
  subscript: ['sub'],
  superscript: ['sup'],
  table: ['table'],
  term: ['dfn'],
  textbox: ['input', 'textarea'],
  time: ['time'],
  'graphics-document': ['svg'],
};

const DYNAMIC_TEXT = Symbol('dynamic text');
const UNKNOWN_SPREAD_VALUE = Symbol('unknown spread value');

function templateText(node) {
  if (node.expressions.length > 0) return DYNAMIC_TEXT;
  return node.quasis[0].value.cooked ?? '';
}

function staticText(expression) {
  const node = unwrapTypeSyntax(expression);
  if (!node) return '';
  switch (node.type) {
    case 'Literal':
      return /^["']/.test(node.raw ?? '') ? node.value : '';
    case 'TemplateLiteral':
      return templateText(node);
    case 'Identifier':
      return node.name === 'undefined' ? '' : DYNAMIC_TEXT;
    case 'JSXEmptyExpression':
      return '';
    default:
      return DYNAMIC_TEXT;
  }
}

function roles(node) {
  const text = staticText(knownAttributeValue(node, 'role'));
  return text === DYNAMIC_TEXT ? [] : text.split(/\s+/);
}

function hasId(node) {
  const text = staticText(knownAttributeValue(node, 'id'));
  return text === DYNAMIC_TEXT || /^\S+$/.test(text);
}

function hasName(node, attributeName) {
  const text = staticText(knownAttributeValue(node, attributeName));
  return text === DYNAMIC_TEXT || text.trim() !== '';
}

function hasSelectionState(node) {
  const value = knownAttributeValue(node, 'aria-selected');
  if (value === null) return true;
  if (value?.type === 'Literal' && [true, false].includes(value.value))
    return true;
  const text = staticText(value);
  return text === DYNAMIC_TEXT || text === 'true' || text === 'false';
}

function isNamedListbox(node) {
  return (
    roles(node).includes('listbox') &&
    hasId(node) &&
    (hasName(node, 'aria-label') || hasName(node, 'aria-labelledby'))
  );
}

function isOptionOrComponent(node) {
  return (
    roles(node).includes('option') ||
    node.name.type !== 'JSXIdentifier' ||
    /^[A-Z]/.test(node.name.name)
  );
}

function isRenderedChild(child) {
  if (child.type === 'JSXExpressionContainer')
    return child.expression.type !== 'JSXEmptyExpression';
  if (child.type === 'JSXText')
    return /[^ \t\r\n]/.test(child.value) || !/[\r\n]/.test(child.value);
  return true;
}

function unwrapTypeSyntax(node) {
  switch (node?.type) {
    case 'TSAsExpression':
    case 'TSSatisfiesExpression':
    case 'TSNonNullExpression':
    case 'TSTypeAssertion':
    case 'TSInstantiationExpression':
      return unwrapTypeSyntax(node.expression);
    default:
      return node;
  }
}

function propertyName({ key, computed }) {
  if (!computed && key.type === 'Identifier') return key.name;
  return staticText(key);
}

function jsxAttributeValue(attribute) {
  const value = attribute.value;
  if (value?.type === 'JSXExpressionContainer')
    return unwrapTypeSyntax(value.expression);
  return value;
}

function* spreadAssignments(expression, name) {
  const node = unwrapTypeSyntax(expression);
  switch (node.type) {
    case 'ObjectExpression':
      yield* propAssignments(node.properties, name);
      return;
    case 'Literal':
    case 'ArrayExpression':
    case 'TemplateLiteral':
      return;
    default:
      yield { value: UNKNOWN_SPREAD_VALUE, definite: false };
  }
}

function* objectAssignment(property, name) {
  const key = propertyName(property);
  if (key === name)
    yield { value: unwrapTypeSyntax(property.value), definite: true };
  else if (key === DYNAMIC_TEXT)
    yield { value: unwrapTypeSyntax(property.value), definite: false };
}

function* entryAssignments(entry, name) {
  switch (entry.type) {
    case 'JSXSpreadAttribute':
    case 'SpreadElement':
      yield* spreadAssignments(entry.argument, name);
      return;
    case 'Property':
      yield* objectAssignment(entry, name);
      return;
    case 'JSXAttribute':
      if (entry.name.name === name)
        yield { value: jsxAttributeValue(entry), definite: true };
  }
}

// Walk assignments from last to first. Callers stop at the first definite key.
function* propAssignments(entries, name) {
  for (const entry of entries.toReversed())
    yield* entryAssignments(entry, name);
}

// Unproven spread keys cannot establish required attributes or hide known roles.
function knownAttributeValue(node, name) {
  for (const assignment of propAssignments(node.attributes, name)) {
    if (assignment.definite) return assignment.value;
  }
  return undefined;
}

function mayContainAssignedOption(node) {
  for (const assignment of propAssignments(node.attributes, 'children')) {
    const possible = mayContainOption(assignment.value);
    if (possible || assignment.definite) return possible;
  }
  return false;
}

function mayContainChildOption(element) {
  const children = element.children.filter(isRenderedChild);
  if (children.length > 0) return children.some(mayContainOption);
  return mayContainAssignedOption(element.openingElement);
}

function mayContainOption(expression) {
  const child = unwrapTypeSyntax(expression);
  if (!child) return false;
  if (child === UNKNOWN_SPREAD_VALUE) return true;
  switch (child.type) {
    case 'JSXElement':
      return (
        isOptionOrComponent(child.openingElement) ||
        mayContainChildOption(child)
      );
    case 'JSXFragment':
      return child.children.some(mayContainOption);
    case 'JSXExpressionContainer':
      return mayContainOption(child.expression);
    case 'ArrayExpression':
      return child.elements.some(mayContainOption);
    case 'SpreadElement':
      return mayContainOption(child.argument);
    case 'JSXText':
      return false;
    default:
      return staticText(child) === DYNAMIC_TEXT;
  }
}

function hasOptionContent(node) {
  return (
    node.parent?.type === 'JSXElement' && mayContainChildOption(node.parent)
  );
}

function insideNamedListbox(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (parent.type !== 'JSXElement') continue;
    if (isNamedListbox(parent.openingElement)) return true;
  }
  return false;
}

// ARIA composite widgets can render richer options than native selects.
function isCompositeRole(node, role) {
  if (role === 'listbox') return isNamedListbox(node) && hasOptionContent(node);
  if (role !== 'option') return false;
  return hasId(node) && hasSelectionState(node) && insideNamedListbox(node);
}

function checkRole(context, node, role) {
  if (!Object.hasOwn(NATIVE_TAGS, role)) return;
  const tags = NATIVE_TAGS[role];
  if (tags.includes(node.name.name) || isCompositeRole(node, role)) return;
  context.report({
    node,
    message: `Use native ${tags.join(' or ')} for role="${role}".`,
  });
}

export const nativeSemanticsRule = {
  create(context) {
    return {
      JSXOpeningElement(node) {
        for (const role of roles(node)) checkRole(context, node, role);
      },
    };
  },
};
