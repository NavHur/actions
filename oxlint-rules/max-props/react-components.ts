// React components: wrappers resolved through oxlint's scope manager, and the functions they wrap.

import type { Context, ESTree } from 'vite-plus/lint/plugins'
import { addCandidate, fileStem, type Checker } from './candidates.ts'
import { componentShape } from './component-types.ts'
import {
  bindingEvidence,
  countType,
  AMBIENT_LIBRARY_NAMESPACES,
  importedName,
  keyName,
  namePath,
  typeReference,
  unknown,
  type Count,
  type MaybeType,
  type TypeScope,
} from './prop-count.ts'

type FunctionNode = ESTree.Function | ESTree.ArrowFunctionExpression

const COMPONENT_NAME = /^[A-Z]/

export const REACT_MODULE = 'react'

export const AMBIENT_REACT = 'React'

const WRAPPERS = new Set(['memo', 'forwardRef'])

// forwardRef<Ref, Props>: the props type is the second type argument.
const FORWARD_REF_PROPS_ARGUMENT = 1

export const RESOLUTION_DEPTH = 3

type Variable = ReturnType<Context['sourceCode']['getScope']>['variables'][number]

function resolvedVariable(
  identifier: ESTree.IdentifierReference,
  context: Context,
): Variable | undefined {
  for (
    let scope: ReturnType<Context['sourceCode']['getScope']> | null =
      context.sourceCode.getScope(identifier);
    scope !== null;
    scope = scope.upper
  ) {
    const reference = scope.references.find((candidate) => candidate.identifier === identifier)
    if (reference !== undefined) return reference.resolved ?? undefined
  }
  return undefined
}

// The value definition: `type X` and `interface X` do not shadow a value `X`.
function valueDefinition(variable: Variable | undefined) {
  return variable?.defs.find((definition) => (definition.type as string) !== 'Type')
}

function importSource(node: ESTree.Node | null): string | undefined {
  if (node?.type === 'ImportDeclaration') return node.source.value
  if (
    node?.type === 'TSImportEqualsDeclaration' &&
    node.moduleReference.type === 'TSExternalModuleReference'
  )
    return node.moduleReference.expression.value
  return undefined
}

// The React export an identifier is bound to: 'memo', '*' for the namespace, and so on.
function reactExport(
  identifier: ESTree.IdentifierReference,
  context: Context,
  depth: number,
): string | undefined {
  const variable = resolvedVariable(identifier, context)
  if (variable === undefined) return identifier.name === AMBIENT_REACT ? '*' : undefined
  const definition = valueDefinition(variable)
  if (definition?.type === 'ImportBinding')
    return importedReactExport(definition.node, definition.parent)
  if (definition?.type !== 'Variable' || depth === 0) return undefined
  return declaredReactExport(definition.node, definition.name.name, context, depth - 1)
}

function importedReactExport(node: ESTree.Node, parent: ESTree.Node | null) {
  if (importSource(parent ?? node) !== REACT_MODULE) return undefined
  if (node.type === 'ImportSpecifier') {
    const name = importedName(node)
    return name === 'default' ? '*' : name
  }
  return '*'
}

// `const wrap = R.memo` and `const { memo: wrap } = R`.
function declaredReactExport(node: ESTree.Node, name: string, context: Context, depth: number) {
  if (node.type !== 'VariableDeclarator' || node.init === null) return undefined
  if (node.id.type === 'Identifier') return wrapperName(node.init, context, depth)
  if (node.id.type !== 'ObjectPattern' || reactExportOf(node.init, context, depth) !== '*')
    return undefined
  return destructuredKey(node.id, name)
}

// The key `name` is destructured from: `{ memo: wrap }` gives `memo` for `wrap`.
function destructuredKey(pattern: ESTree.ObjectPattern, name: string) {
  for (const entry of pattern.properties) {
    const binds = entry.type === 'Property' && namePath(entry.value)[0] === name
    if (binds) return keyName(entry.key, entry.computed)
  }
  return undefined
}

function reactExportOf(expression: ESTree.Expression, context: Context, depth: number) {
  if (expression.type === 'Identifier') return reactExport(expression, context, depth)
  if (expression.type !== 'MemberExpression' || expression.computed) return undefined
  if (reactExportOf(expression.object, context, depth) !== '*') return undefined
  return namePath(expression.property)[0]
}

function wrapperName(expression: ESTree.Expression, context: Context, depth: number) {
  const name = reactExportOf(expression, context, depth)
  return name !== undefined && WRAPPERS.has(name) ? name : undefined
}

function wrapperCall(
  node: ESTree.Node | null | undefined,
  context: Context,
): WrapperCall | undefined {
  if (node?.type !== 'CallExpression') return undefined
  const name = wrapperName(node.callee, context, RESOLUTION_DEPTH)
  return name === undefined ? undefined : { call: node, name }
}

interface Target {
  fn?: FunctionNode
  evidence: Count[]
}

interface WrapperCall {
  call: ESTree.CallExpression
  name: string
}

// Parentheses and `satisfies`/`as` around a value, with the `satisfies` types.
export function unwrapValue(expression: ESTree.Expression) {
  const hints: ESTree.TSType[] = []
  let value = expression
  while (
    value.type === 'ParenthesizedExpression' ||
    value.type === 'TSSatisfiesExpression' ||
    value.type === 'TSAsExpression'
  ) {
    if (value.type === 'TSSatisfiesExpression') hints.push(value.typeAnnotation)
    value = value.expression
  }
  return { value, hints }
}

function isFunction(node: ESTree.Node | null | undefined): node is FunctionNode {
  return (
    node?.type === 'ArrowFunctionExpression' ||
    node?.type === 'FunctionExpression' ||
    node?.type === 'FunctionDeclaration'
  )
}

export function functionEvidence(fn: FunctionNode, scope: TypeScope) {
  return bindingEvidence(fn.params[0], scope)
}

// A wrapper's own type arguments: forwardRef<Ref, Props>, and memo<T> read as ruling 4 says.
function wrapperEvidence(wrapper: WrapperCall, checker: Checker): Count[] {
  const args = wrapper.call.typeArguments?.params ?? []
  if (wrapper.name !== 'memo') return [countType(args[FORWARD_REF_PROPS_ARGUMENT], checker.scope)]
  return memoArgumentEvidence(args[0], checker)
}

// `const C: T` and `satisfies T`: props only when T is a component type.
function componentTypeEvidence(type: MaybeType, checker: Checker): Count[] {
  if (type === null || type === undefined) return []
  const shape = componentShape(type, checker)
  if (shape.kind === 'component') return [shape.props]
  if (shape.kind === 'unknown' && isModuleHint(type, checker.scope)) return [unknown(shape.reason)]
  return []
}

// A module-declared or imported root is reported; an ambient library namespace is silent; any other
// unbound name is silent only inside a function, where a lexical type may bind it (ruling 1).
function isModuleHint(type: ESTree.TSType, scope: TypeScope) {
  if (type.type !== 'TSTypeReference') return true
  const [root = ''] = typeReference(type).path
  const { module } = scope
  if (module.types.has(root) || module.imports.has(root) || module.otherTypes.has(root)) return true
  if (AMBIENT_LIBRARY_NAMESPACES.has(root) && typeReference(type).path.length > 1) return false
  return !insideFunction(type)
}

function insideFunction(node: ESTree.Node) {
  for (let up = node.parent; up; up = up.parent) if (isFunction(up)) return true
  return false
}

// memo<T> (ruling 4): a component type's props, else T is props. An opaque T adds nothing.
function memoArgumentEvidence(type: MaybeType, checker: Checker): Count[] {
  if (type === null || type === undefined) return []
  const shape = componentShape(type, checker)
  switch (shape.kind) {
    case 'component':
      return [shape.props]
    case 'props':
      return [countType(type, checker.scope)]
    case 'unknown':
      return [unknown(shape.reason)]
    default:
      return []
  }
}

// The function a value is, past wrappers and module-local references, with wrapper evidence.
export function resolveTarget(
  expression: ESTree.Expression,
  checker: Checker,
  depth: number,
): Target {
  const { value, hints } = unwrapValue(expression)
  const evidence = hints.flatMap((hint) => componentTypeEvidence(hint, checker))
  const inner = innerTarget(value, checker, depth)
  return { fn: inner.fn, evidence: [...evidence, ...inner.evidence] }
}

function innerTarget(value: ESTree.Expression, checker: Checker, depth: number): Target {
  if (isFunction(value)) return { fn: value, evidence: [] }
  const wrapper = wrapperCall(value, checker.context)
  if (wrapper !== undefined) return wrappedTarget(wrapper, checker, depth)
  if (value.type !== 'Identifier' || depth === 0) return { evidence: [] }
  return referencedTarget(value, checker, depth - 1)
}

function wrappedTarget(wrapper: WrapperCall, checker: Checker, depth: number): Target {
  const [first] = wrapper.call.arguments
  const own = wrapperEvidence(wrapper, checker)
  if (first === undefined || first.type === 'SpreadElement') return { evidence: own }
  const inner = resolveTarget(first, checker, depth)
  return { fn: inner.fn, evidence: [...own, ...inner.evidence] }
}

function referencedTarget(
  identifier: ESTree.IdentifierReference,
  checker: Checker,
  depth: number,
): Target {
  const definition = valueDefinition(resolvedVariable(identifier, checker.context))
  if (definition?.type === 'FunctionName' && isFunction(definition.node))
    return { fn: definition.node, evidence: [] }
  const node = definition?.type === 'Variable' ? definition.node : undefined
  if (node?.type !== 'VariableDeclarator' || node.init === null) return { evidence: [] }
  const target = resolveTarget(node.init, checker, depth)
  const annotation =
    node.id.type === 'Identifier' ? node.id.typeAnnotation?.typeAnnotation : undefined
  return {
    fn: target.fn,
    evidence: [...componentTypeEvidence(annotation, checker), ...target.evidence],
  }
}

function rendersJsx(expression: ESTree.Node | null | undefined): boolean {
  switch (expression?.type) {
    case 'JSXElement':
    case 'JSXFragment':
      return true
    case 'ParenthesizedExpression':
      return rendersJsx(expression.expression)
    case 'ConditionalExpression':
      return rendersJsx(expression.consequent) || rendersJsx(expression.alternate)
    case 'LogicalExpression':
      return rendersJsx(expression.left) || rendersJsx(expression.right)
    default:
      return false
  }
}

function returnsJsx(statement: ESTree.Node | null | undefined): boolean {
  switch (statement?.type) {
    case 'ReturnStatement':
      return rendersJsx(statement.argument)
    case 'IfStatement':
      return returnsJsx(statement.consequent) || returnsJsx(statement.alternate)
    case 'BlockStatement':
      return statement.body.some(returnsJsx)
    default:
      return false
  }
}

// The bounded classifier: a function without a name is a component only if it renders JSX.
function functionRendersJsx(fn: FunctionNode) {
  return fn.body?.type === 'BlockStatement' ? returnsJsx(fn.body) : rendersJsx(fn.body)
}

function addTarget(
  checker: Checker,
  target: Target,
  site: { name: string; node: ESTree.Node; maybeComponent: boolean },
) {
  const { fn } = target
  const own = fn === undefined ? [] : functionEvidence(fn, checker.scope)
  addCandidate(checker, fn ?? site.node, { ...site, evidence: [...own, ...target.evidence] })
}

// The name a wrapped component is known by: its binding, assignment target, or function.
function siteName(call: ESTree.Node, fn: FunctionNode | undefined, context: Context) {
  const parent = outerValue(call).parent
  if (parent?.type === 'VariableDeclarator' && parent.id.type === 'Identifier')
    return parent.id.name
  if (parent?.type === 'AssignmentExpression')
    return namePath(parent.left).at(-1) ?? fileStem(context.filename)
  return fn?.id?.name ?? fileStem(context.filename)
}

function outerValue(node: ESTree.Node): ESTree.Node {
  const parent = node.parent
  const wraps =
    parent?.type === 'ParenthesizedExpression' ||
    parent?.type === 'TSSatisfiesExpression' ||
    parent?.type === 'TSAsExpression'
  return wraps ? outerValue(parent) : node
}

function bindingAnnotation(node: ESTree.Node): MaybeType {
  const parent = outerValue(node).parent
  if (parent?.type !== 'VariableDeclarator' || parent.id.type !== 'Identifier') return undefined
  return parent.id.typeAnnotation?.typeAnnotation
}

function checkWrapper(checker: Checker, call: ESTree.CallExpression) {
  const outer = outerValue(call)
  if (wrapperCall(outer.parent, checker.context) !== undefined) return
  const target = resolveTarget(outer as ESTree.Expression, checker, RESOLUTION_DEPTH)
  const evidence = [...componentTypeEvidence(bindingAnnotation(call), checker), ...target.evidence]
  const name = siteName(call, target.fn, checker.context)
  addTarget(checker, { fn: target.fn, evidence }, { name, node: call, maybeComponent: false })
}

function checkDeclarator(checker: Checker, node: ESTree.VariableDeclarator) {
  if (node.id.type !== 'Identifier' || !COMPONENT_NAME.test(node.id.name) || node.init === null)
    return
  const { value, hints } = unwrapValue(node.init)
  if (!isFunction(value)) return
  const annotation = node.id.typeAnnotation?.typeAnnotation
  const evidence = [annotation, ...hints].flatMap((hint) => componentTypeEvidence(hint, checker))
  addTarget(
    checker,
    { fn: value, evidence },
    { name: node.id.name, node: node.id, maybeComponent: false },
  )
}

function checkFunctionDeclaration(checker: Checker, node: ESTree.Function) {
  if (node.id === null || !COMPONENT_NAME.test(node.id.name)) return
  addTarget(
    checker,
    { fn: node, evidence: [] },
    { name: node.id.name, node: node.id, maybeComponent: false },
  )
}

// `export default function (props) {}` and `export default (props) => ...`.
function checkDefaultExport(checker: Checker, node: ESTree.ExportDefaultDeclaration) {
  const declared = node.declaration
  if (declared.type === 'TSInterfaceDeclaration') return
  const { value: declaration, hints } =
    declared.type === 'FunctionDeclaration' ? { value: declared, hints: [] } : unwrapValue(declared)
  if (!isFunction(declaration) || declaration.id) return
  const name = fileStem(checker.context.filename)
  const site = { name, node: declaration, maybeComponent: !functionRendersJsx(declaration) }
  const evidence = hints.flatMap((hint) => componentTypeEvidence(hint, checker))
  addTarget(checker, { fn: declaration, evidence }, site)
}

export function reactVisitor(checker: Checker) {
  return {
    FunctionDeclaration: (node: ESTree.Function) => checkFunctionDeclaration(checker, node),
    VariableDeclarator: (node: ESTree.VariableDeclarator) => checkDeclarator(checker, node),
    ExportDefaultDeclaration: (node: ESTree.ExportDefaultDeclaration) =>
      checkDefaultExport(checker, node),
    CallExpression(node: ESTree.CallExpression) {
      if (wrapperCall(node, checker.context) !== undefined) checkWrapper(checker, node)
    },
  }
}
