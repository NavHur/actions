// Rejects an object literal that writes out most of a fixture type's fields, so tests build
// fixtures with one factory and a new field costs one edit there. Expected values passed to
// `expect(...)` are exempt.

const DEFAULT_MIN_FIELDS = 8;

const TYPE_WRAPPERS = new Set([
  'TSAsExpression',
  'TSSatisfiesExpression',
  'TSNonNullExpression',
  'TSTypeAssertion',
  'ParenthesizedExpression',
]);

function keyName(property) {
  if (property.type !== 'Property') return undefined;
  if (!property.computed && property.key.type === 'Identifier') {
    return property.key.name;
  }
  return staticKey(property.key);
}

function staticKey(node) {
  let key = node;
  while (TYPE_WRAPPERS.has(key.type)) key = key.expression;
  if (key.type === 'TemplateLiteral' && key.expressions.length === 0) {
    return key.quasis[0].value.cooked;
  }
  return key.type === 'Literal' ? key.value : undefined;
}

function writtenFields(object, fields) {
  return object.properties.filter((property) => fields.has(keyName(property)))
    .length;
}

function memberRoot(node) {
  let current = node;
  while (current.type === 'MemberExpression') current = current.object;
  return current;
}

function isFactoryMember(callee) {
  if (callee.type !== 'MemberExpression') return false;
  const name = callee.computed
    ? staticKey(callee.property)
    : callee.property.name;
  return name === 'configure' || name === 'extend';
}

function isExpectFunction(callee) {
  const root = memberRoot(callee);
  if (root.type !== 'CallExpression') return root.name === 'expect';
  const factory = root.callee;
  return isFactoryMember(factory) && isExpectFunction(factory.object);
}

/** A matcher follows an assertion call such as expect(x) or expect.soft(x). */
function isExpectedValue(object) {
  let argument = object;
  while (TYPE_WRAPPERS.has(argument.parent?.type)) argument = argument.parent;
  const { parent } = argument;
  if (
    parent?.type !== 'CallExpression' ||
    parent.callee.type !== 'MemberExpression' ||
    !parent.arguments.includes(argument)
  ) {
    return false;
  }
  const assertion = memberRoot(parent.callee);
  return (
    assertion.type === 'CallExpression' &&
    !isFactoryMember(assertion.callee) &&
    isExpectFunction(assertion.callee)
  );
}

function message({ name, factory }) {
  const what = name === undefined ? 'fixture' : `${name} fixture`;
  return `Hand-written ${what}. Build it with ${factory}, passing only the fields the test needs.`;
}

// The fields and factory name one project's fixture type, so they have no default. The schema
// checks options that are given; a rule enabled without any fails here.
function fixtureOptions(context) {
  const options = context.options[0];
  if (options === undefined) {
    throw new Error(
      'guards/no-hand-written-fixture needs options { fields: [...], factory: "..." }',
    );
  }
  return {
    fields: new Set(options.fields),
    minFields: options.minFields ?? DEFAULT_MIN_FIELDS,
    message: message(options),
  };
}

export const noHandWrittenFixture = {
  meta: {
    type: 'suggestion',
    docs: { description: "Build test fixtures with the project's factory, not by hand." },
    schema: [
      {
        type: 'object',
        properties: {
          fields: { type: 'array', items: { type: 'string' }, minItems: 1 },
          factory: { type: 'string', minLength: 1 },
          minFields: { type: 'integer', minimum: 1 },
          name: { type: 'string', minLength: 1 },
        },
        required: ['fields', 'factory'],
        additionalProperties: false,
      },
    ],
  },
  create(context) {
    const { fields, minFields, message: text } = fixtureOptions(context);
    return {
      ObjectExpression(node) {
        if (writtenFields(node, fields) >= minFields && !isExpectedValue(node)) {
          context.report({ node, message: text });
        }
      },
    };
  },
};
