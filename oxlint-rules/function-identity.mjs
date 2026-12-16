// Resolve recursive calls by binding so shadowed names and unrelated owners stay distinct.
const WRAPPERS = new Set([
  'TSAsExpression', 'TSSatisfiesExpression', 'TSNonNullExpression',
  'TSTypeAssertion', 'TSInstantiationExpression', 'ParenthesizedExpression', 'ChainExpression',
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
      return assignmentName(unwrap(parent.left));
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
  if (computed) key = unwrap(key);
  if (key.type === 'PrivateIdentifier') return `#${key.name}`;
  if (!computed && key.type === 'Identifier') return key.name;
  if (key.type === 'Literal' && !key.regex && !key.bigint) {
    return String(key.value);
  }
  return null;
}

function identifierRefersToNode(sourceCode, callee, node) {
  for (const variable of bindings(sourceCode, callee, node)) {
    if (
      assignedToVariable(variable, node) ||
      variable.defs.some((def) => definitionInitializesNode(def, node))
    ) return true;
  }
  return false;
}

function* bindings(sourceCode, identifier, owner) {
  const seen = new Set();
  let variable = resolveVariable(sourceCode, identifier);
  while (variable && !seen.has(variable)) {
    seen.add(variable);
    yield variable;
    variable = capturedBinding(sourceCode, variable, owner);
  }
}

function reassignedBetween(variable, capture, owner) {
  const start = Math.min(capture.range[0], owner.range[0]);
  const end = Math.max(capture.range[0], owner.range[0]);
  const isVar = variable.defs.some((def) => def.parent?.kind === 'var');
  return variable.references.some((ref) =>
    ref.isWrite() && (!ref.init || isVar) &&
    start < ref.identifier.range[0] && ref.identifier.range[0] < end,
  );
}

function constInitializer(variable) {
  const definition = variable.defs.find(
    (def) => def.type === 'Variable' && def.parent.kind === 'const',
  );
  if (definition?.node.id.type !== 'Identifier') return null;
  return unwrap(definition.node.init);
}

function capturedBinding(sourceCode, variable, owner) {
  const value = constInitializer(variable);
  if (value?.type !== 'Identifier') return null;
  const target = resolveVariable(sourceCode, value);
  return target && !reassignedBetween(target, value, owner) ? target : null;
}

function assignmentTarget(node) {
  const assignment = wrappedValue(node).parent;
  if (assignment?.type !== 'AssignmentExpression') return null;
  return assignment.operator === '=' && unwrap(assignment.right) === node
    ? unwrap(assignment.left)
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

function* receiverPaths(sourceCode, receiver) {
  const seen = new Set();
  const path = [];
  let node = unwrap(receiver);
  while (node) {
    while (node.type === 'MemberExpression') {
      path.push(node);
      node = unwrap(node.object);
    }
    const variable = resolveVariable(sourceCode, node);
    if (!variable || seen.has(variable)) return;
    seen.add(variable);
    yield { variable, capture: node, path: [...path] };
    node = constInitializer(variable);
  }
}

function sameProperty(left, right) {
  return sameMemberKey(left.property, left.computed, right.property, right.computed);
}

function writesBetween(member, left, right) {
  const position = member.range[0];
  const a = left.range[0], b = right.range[0];
  if (position <= Math.min(a, b) || position >= Math.max(a, b)) return false;
  return isWriteTarget(wrappedValue(member));
}

function isWriteTarget(target) {
  const parent = target.parent;
  switch (parent.type) {
    case 'AssignmentExpression':
    case 'ForInStatement':
    case 'ForOfStatement':
      return parent.left === target;
    case 'AssignmentPattern':
      return parent.left === target && isWriteTarget(parent);
    case 'Property':
      return parent.value === target && isWriteTarget(parent);
    case 'RestElement':
    case 'ArrayPattern':
    case 'ObjectPattern':
      return isWriteTarget(parent);
    case 'UpdateExpression':
      return true;
    case 'UnaryExpression':
      return parent.operator === 'delete';
    default:
      return false;
  }
}

function accessesProperty(object, property) {
  const member = object.parent;
  return member.type === 'MemberExpression' && member.object === object &&
    sameProperty(member, property);
}

function constAlias(sourceCode, object) {
  const declaration = object.parent;
  if (declaration.type !== 'VariableDeclarator' || declaration.init !== object ||
      declaration.id.type !== 'Identifier' || declaration.parent.kind !== 'const') return;
  return sourceCode.getDeclaredVariables(declaration)[0];
}

function* receiverReferences(sourceCode, variable, capture, seen) {
  if (seen.has(variable)) return;
  seen.add(variable);
  for (const { identifier } of variable.references) {
    if (reassignedBetween(variable, capture, identifier)) continue;
    yield* aliasedObjects(sourceCode, wrappedValue(identifier), seen);
  }
}

function* aliasedObjects(sourceCode, object, seen) {
  yield object;
  const alias = constAlias(sourceCode, object);
  if (alias) yield* receiverReferences(sourceCode, alias, object, seen);
}

function* matchingMembers(objects, property) {
  for (const object of objects) {
    if (accessesProperty(object, property)) yield object.parent;
  }
}

function* nestedObjects(sourceCode, members) {
  for (const member of members) {
    yield* aliasedObjects(sourceCode, wrappedValue(member), new Set());
  }
}

function writesReceiver(sourceCode, left, right) {
  let objects = receiverReferences(sourceCode, left.variable, left.capture, new Set());
  for (let i = left.path.length - 1; i >= 0; i--) {
    const members = [...matchingMembers(objects, left.path[i])];
    if (members.some((member) => writesBetween(member, left.path[i], right.path[i]))) return true;
    objects = nestedObjects(sourceCode, members);
  }
  return false;
}

function sameReceiverPath(left, right) {
  return left.variable === right.variable &&
    !reassignedBetween(left.variable, left.capture, right.capture) &&
    left.path.length === right.path.length &&
    left.path.every((member, index) => sameProperty(member, right.path[index]));
}

function sameReceiverBinding(sourceCode, receiver, target) {
  const owners = [...receiverPaths(sourceCode, target)];
  for (const path of [...receiverPaths(sourceCode, receiver)].reverse()) {
    const owner = owners.find((candidate) => sameReceiverPath(path, candidate));
    if (!owner) continue;
    return !writesReceiver(sourceCode, path, owner);
  }
  return false;
}

export function resolveVariable(sourceCode, identifier) {
  if (identifier.type !== 'Identifier') return null;
  const scope = sourceCode.getScope(identifier);
  return scope.references.find((ref) => ref.identifier === identifier)?.resolved ?? null;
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
