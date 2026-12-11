// Component types, classified for the places React expects one.

import type { ESTree } from 'vite-plus/lint/plugins'
import type { Checker } from './candidates.ts'
import {
  AMBIGUOUS_UTILITIES,
  PASS_THROUGH_UTILITIES,
  allOf,
  ambiguousUtility,
  bindingEvidence,
  countType,
  evaluationReason,
  heritageReference,
  largestOf,
  typeReference,
  type Count,
  type MaybeType,
  type Module,
  type Reference,
  type TypeDeclaration,
  type TypeScope,
} from './prop-count.ts'
import {
  AMBIENT_REACT,
  REACT_MODULE,
  RESOLUTION_DEPTH,
  functionEvidence,
  resolveTarget,
} from './react-components.ts'

// What a type means where React expects a component type (memo<T>, `const C: T`, `satisfies T`).
type ComponentShape =
  | { kind: 'component'; props: Count }
  | { kind: 'props' }
  | { kind: 'opaque' }
  | { kind: 'unknown'; reason: string }

const COMPONENT_TYPES = new Set([
  'FC',
  'FunctionComponent',
  'VFC',
  'ComponentType',
  'ExoticComponent',
  'NamedExoticComponent',
  'ForwardRefExoticComponent',
])

const RENDER_TYPES = new Set(['ReactNode', 'ReactElement', 'ReactPortal'])
const KEY_UTILITIES = new Set(['Record', 'Pick', 'Omit'])

function isReactComponentType(reference: Reference, module: Module) {
  const [root = '', ...rest] = reference.path
  const qualified = rest.length > 0
  // `import { FC as Component }` names React's FC by its imported name.
  const exported = qualified ? rest.at(-1) : (module.imports.get(root)?.imported ?? root)
  if (!COMPONENT_TYPES.has(exported ?? '')) return false
  return isReactBinding(root, qualified, module)
}

// Local aliases/interfaces do not shadow qualified ambient React types; namespaces and enums do.
// Classes are conservatively treated as shadowing, including potentially merged declarations.
function isReactBinding(root: string, qualified: boolean, module: Module) {
  const binding = module.imports.get(root)
  if (binding !== undefined) return binding.source === REACT_MODULE
  return qualified && root === AMBIENT_REACT && !module.otherTypes.has(root)
}

function declaresType(name: string, module: Module) {
  return module.types.has(name) || module.otherTypes.has(name)
}

function reactNamespace(root: string, module: Module) {
  if (module.otherTypes.has(root)) return false
  const binding = module.imports.get(root)
  if (binding === undefined) return root === AMBIENT_REACT
  return binding.source === REACT_MODULE && ['*', 'default'].includes(binding.imported)
}

function jsxNamespace(root: string, module: Module) {
  if (module.otherTypes.has(root)) return false
  const binding = module.imports.get(root)
  if (binding === undefined) return root === 'JSX'
  return binding.source === REACT_MODULE && binding.imported === 'JSX'
}

function reactRenderReference(reference: Reference, module: Module) {
  const [root = '', ...rest] = reference.path
  const binding = module.imports.get(root)
  const member = rest.join('.')
  if (member === 'JSX.Element') return reactNamespace(root, module)
  if (member === 'Element') return jsxNamespace(root, module)
  if (member !== '') return RENDER_TYPES.has(member) && reactNamespace(root, module)
  return (
    !declaresType(root, module) &&
    binding?.source === REACT_MODULE &&
    RENDER_TYPES.has(binding.imported)
  )
}

function rendersElement(type: MaybeType, module: Module): boolean {
  if (type?.type === 'TSNullKeyword') return true
  if (type?.type === 'TSUnionType') return type.types.every((part) => rendersElement(part, module))
  return type?.type === 'TSTypeReference' && reactRenderReference(typeReference(type), module)
}

function signatureShape(
  signature: ESTree.TSFunctionType | ESTree.TSCallSignatureDeclaration,
  scope: TypeScope,
): ComponentShape {
  if (!rendersElement(signature.returnType?.typeAnnotation, scope.module))
    return { kind: 'unknown', reason: 'its call signature does not return a React element type' }
  return { kind: 'component', props: allOf(bindingEvidence(signature.params[0], scope)) }
}

// Element-returning signatures make a component; ambiguous signatures remain unknown.
function membersShape(members: ESTree.TSSignature[], scope: TypeScope): ComponentShape {
  const calls = members.filter((member) => member.type === 'TSCallSignatureDeclaration')
  if (calls.length === 0) return { kind: 'props' }
  return overloadsShape(calls.map((call) => signatureShape(call, scope)))
}

function shapeUnknown(shapes: ComponentShape[]) {
  return shapes.find((shape) => shape.kind === 'unknown')
}

function componentProps(shapes: ComponentShape[]) {
  return shapes.flatMap((shape) => (shape.kind === 'component' ? [shape.props] : []))
}

// Overloads and intersections: unknown first, then component parts (other members are statics).
function overloadsShape(shapes: ComponentShape[]): ComponentShape {
  const missing = shapeUnknown(shapes)
  if (missing !== undefined) return missing
  const props = componentProps(shapes)
  if (props.length > 0) return { kind: 'component', props: largestOf(props) }
  if (shapes.some((shape) => shape.kind === 'opaque')) return { kind: 'opaque' }
  return { kind: 'props' }
}

function unionShape(shapes: ComponentShape[]): ComponentShape {
  const kinds = new Set(shapes.map((shape) => shape.kind))
  if (kinds.size <= 1 || kinds.has('unknown')) return overloadsShape(shapes)
  return { kind: 'unknown', reason: 'it is a union of component and props types' }
}

export function componentShape(type: MaybeType, checker: Checker): ComponentShape {
  const { scope } = checker
  switch (type?.type) {
    case 'TSFunctionType':
      return signatureShape(type, scope)
    case 'TSTypeLiteral':
      return membersShape(type.members, scope)
    case 'TSParenthesizedType':
      return componentShape(type.typeAnnotation, checker)
    case 'TSIntersectionType':
      return overloadsShape(type.types.map((part) => componentShape(part, checker)))
    case 'TSUnionType':
      return unionShape(withoutNever(type.types).map((part) => componentShape(part, checker)))
    case 'TSTypeReference':
      return referenceShape(typeReference(type), checker)
    case 'TSTypeQuery':
      return typeofShape(type, checker)
    default:
      return unevaluatedShape(type)
  }
}

// Evaluation-dependent forms stay unknown rather than passing as plain props.
function unevaluatedShape(type: MaybeType): ComponentShape {
  const reason = type == null ? undefined : evaluationReason(type)
  return reason === undefined ? { kind: 'props' } : { kind: 'unknown', reason }
}

function withoutNever(types: ESTree.TSType[]) {
  return types.filter((type) => type.type !== 'TSNeverKeyword')
}

function referenceShape(reference: Reference, checker: Checker): ComponentShape {
  const { module } = checker.scope
  const [root = '', ...rest] = reference.path
  if (isReactComponentType(reference, module))
    return { kind: 'component', props: countType(reference.args[0], checker.scope) }
  if (rest.length === 0 && module.types.has(root)) return localShape(root, checker)
  if (rest.length === 0 && module.imports.has(root) && AMBIGUOUS_UTILITIES.has(root))
    return { kind: 'unknown', reason: ambiguousUtility(root) }
  return foreignShape(root, rest.length > 0, module)
}

// Library utilities and React types are props; only imported foreign types are opaque.
function foreignShape(root: string, qualified: boolean, module: Module): ComponentShape {
  if (isReactBinding(root, qualified, module)) return { kind: 'props' }
  if (module.imports.has(root)) return { kind: 'opaque' }
  if (
    !qualified &&
    !declaresType(root, module) &&
    (PASS_THROUGH_UTILITIES.has(root) || KEY_UTILITIES.has(root))
  )
    return { kind: 'props' }
  return {
    kind: 'unknown',
    reason: `\`${root}\` is not a resolved component or props type in this module`,
  }
}

function localShape(name: string, checker: Checker): ComponentShape {
  const { scope } = checker
  if (scope.seen.has(name)) return { kind: 'props' }
  const inner = { ...checker, scope: { module: scope.module, seen: new Set(scope.seen).add(name) } }
  const declarations = scope.module.types.get(name) ?? []
  return overloadsShape(
    declarations.flatMap((declaration) => declarationShapes(declaration, inner)),
  )
}

function declarationShapes(declaration: TypeDeclaration, checker: Checker): ComponentShape[] {
  if (declaration.type === 'TSTypeAliasDeclaration')
    return [componentShape(declaration.typeAnnotation, checker)]
  const inherited = declaration.extends.map((heritage) =>
    referenceShape(heritageReference(heritage), checker),
  )
  return [membersShape(declaration.body.body, checker.scope), ...inherited]
}

// `typeof Card`: a local function and its contextual props, with cycles bounded by the active queries.
function typeofShape(type: ESTree.TSTypeQuery, checker: Checker): ComponentShape {
  if (checker.typeQueries.has(type))
    return { kind: 'unknown', reason: 'a recursive typeof component reference' }
  const inner = { ...checker, typeQueries: new Set(checker.typeQueries).add(type) }
  const name = type.exprName
  const target =
    name.type === 'Identifier' ? resolveTarget(name, inner, RESOLUTION_DEPTH) : undefined
  if (target?.fn === undefined)
    return { kind: 'unknown', reason: 'its typeof target is not a resolved function' }
  return {
    kind: 'component',
    props: allOf([...functionEvidence(target.fn, checker.scope), ...target.evidence]),
  }
}
