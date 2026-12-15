// Resolve recursive calls by binding so shadowed names and unrelated owners stay distinct.
const WRAPPERS = new Set([
  'TSAsExpression', 'TSSatisfiesExpression', 'TSNonNullExpression',
  'TSTypeAssertion', 'TSInstantiationExpression', 'ParenthesizedExpression',
]);

function unwrap(node) {
  while (WRAPPERS.has(node?.type)) node = node.expression;
  return node;
}

function wrappedValue(node) {
  while (WRAPPERS.has(node.parent?.type)) node = node.parent;
  return node;
}

export function functionName(node) {
  if (node.id && node.id.name) return node.id.name;
  const parent = wrappedValue(node).parent;
  if (!parent) return '<anonymous>';
  switch (parent.type) {
    case 'VariableDeclarator':
      return parent.id.type === 'Identifier' ? parent.id.name : '<anonymous>';
    case 'AssignmentExpression':
      return assignmentName(parent.left);
    case 'Property':
    case 'MethodDefinition':
    case 'PropertyDefinition':
      return staticPropertyName(parent.key, parent.computed) ?? '<anonymous>';
  }
  return '<anonymous>';
}

function assignmentName(left) {
  if (left.type === 'Identifier') return left.name;
  if (left.type === 'MemberExpression') {
    return staticPropertyName(left.property, left.computed) ?? '<anonymous>';
  }
  return '<anonymous>';
}

function staticPropertyName(key, computed) {
  if (key.type === 'PrivateIdentifier') return `#${key.name}`;
  if (!computed && key.type === 'Identifier') return key.name;
  if (key.type === 'Literal' && !key.regex && !key.bigint) {
    return String(key.value);
  }
  return null;
}

function identifierRefersToNode(sourceCode, callee, node) {
  const seen = new Set();
  let variable = resolveVariable(sourceCode, callee);
  while (variable && !seen.has(variable)) {
    seen.add(variable);
    if (
      assignedToVariable(variable, node) ||
      variable.defs.some((def) => definitionInitializesNode(def, node))
    ) return true;
    variable = aliasTarget(sourceCode, variable);
  }
  return false;
}

function aliasTarget(sourceCode, variable) {
  const [definition] = variable.defs;
  if (definition?.type !== 'Variable' || definition.parent.kind !== 'const') return null;
  if (definition.node.id.type !== 'Identifier') return null;
  const value = unwrap(definition.node.init);
  return value?.type === 'Identifier' ? resolveVariable(sourceCode, value) : null;
}

function assignmentTarget(node) {
  const assignment = wrappedValue(node).parent;
  if (assignment?.type !== 'AssignmentExpression') return null;
  return assignment.operator === '=' && unwrap(assignment.right) === node
    ? assignment.left
    : null;
}

function assignedToVariable(variable, node) {
  const target = assignmentTarget(node);
  return (
    target !== null &&
    variable.references.some((reference) => reference.identifier === target)
  );
}

function definitionInitializesNode(definition, node) {
  switch (definition.type) {
    case 'FunctionName':
    case 'ClassName':
      return definition.node === node;
    case 'Variable':
      return unwrap(definition.node.init) === node;
    default:
      return false;
  }
}

function sameReceiverBinding(sourceCode, left, right) {
  if (left.type === 'MemberExpression' && right.type === 'MemberExpression') {
    return (
      sameMemberKey(
        left.property,
        left.computed,
        right.property,
        right.computed,
      ) && sameReceiverBinding(sourceCode, left.object, right.object)
    );
  }
  if (left.type !== 'Identifier' || right.type !== 'Identifier') return false;
  const variable = resolveVariable(sourceCode, left);
  return (
    variable?.references.some((reference) => reference.identifier === right) ??
    false
  );
}

function resolveVariable(sourceCode, identifier) {
  const scope = sourceCode.getScope(identifier);
  return scope.references.find((ref) => ref.identifier === identifier)?.resolved;
}

function isRecursiveMethodCall(sourceCode, callee, node) {
  if (callee.type !== 'MemberExpression') return false;
  const member = methodMember(node);
  if (!member) return false;
  const key = member.type === 'MemberExpression' ? member.property : member.key;
  return (
    sameMemberKey(key, member.computed, callee.property, callee.computed) &&
    recursiveReceiver(sourceCode, unwrap(callee.object), member, node)
  );
}

function methodMember(node) {
  if (!['FunctionExpression', 'ArrowFunctionExpression'].includes(node.type))
    return null;
  const parent = wrappedValue(node).parent;
  if (!parent) return null;
  const member =
    parent.type === 'AssignmentExpression' ? assignmentTarget(node) : parent;
  return member && isMethodMember(member) ? member : null;
}

function isMethodMember(member) {
  return [
    'MethodDefinition',
    'Property',
    'PropertyDefinition',
    'MemberExpression',
  ].includes(member.type);
}

function sameMemberKey(left, leftComputed, right, rightComputed) {
  const name = staticPropertyName(left, leftComputed);
  return (
    name !== null &&
    (left.type === 'PrivateIdentifier') ===
      (right.type === 'PrivateIdentifier') &&
    name === staticPropertyName(right, rightComputed)
  );
}

function recursiveReceiver(sourceCode, receiver, member, node) {
  if (receiver.type === 'ThisExpression') {
    return (
      node.type === 'FunctionExpression' || member.type === 'PropertyDefinition'
    );
  }
  if (member.type === 'MemberExpression') {
    return sameReceiverBinding(sourceCode, receiver, member.object);
  }
  if (receiver.type !== 'Identifier') return false;
  return recursiveOwner(sourceCode, receiver, member);
}

function recursiveOwner(sourceCode, receiver, member) {
  const owner = member.parent;
  if (owner.type === 'ObjectExpression') {
    return identifierRefersToNode(sourceCode, receiver, owner);
  }
  if (owner.type === 'ClassBody' && member.static) {
    return identifierRefersToNode(sourceCode, receiver, owner.parent);
  }
  return false;
}

function recursionTarget(call, fn) {
  const member = fn.parent;
  if (
    call.type === 'NewExpression' &&
    member?.type === 'MethodDefinition' &&
    member.kind === 'constructor'
  ) {
    return member.parent.parent;
  }
  return fn;
}

export function isRecursiveCall(sourceCode, call, fn) {
  const target = recursionTarget(call, fn);
  const callee = unwrap(call.callee);
  return callee.type === 'Identifier'
    ? identifierRefersToNode(sourceCode, callee, target)
    : isRecursiveMethodCall(sourceCode, callee, fn);
}
