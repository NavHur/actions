// Counting a props type: the names this rule can see, or why it cannot.

import type { ESTree } from 'vite-plus/lint/plugins'

// The count result: the prop names this rule can see, or why it cannot count them.
export type Count =
  | { kind: 'known'; names: ReadonlySet<string> }
  | { kind: 'unknown'; reason: string }

export type TypeDeclaration = ESTree.TSInterfaceDeclaration | ESTree.TSTypeAliasDeclaration

export type MaybeType = ESTree.TSType | null | undefined

type Param = ESTree.ParamPattern | ESTree.BindingPattern | null | undefined

interface ImportBinding {
  source: string
  imported: string
}

// Module-level declarations only: the rule does no lexical scope resolution for types.
export interface Module {
  types: Map<string, TypeDeclaration[]>
  imports: Map<string, ImportBinding>
  otherTypes: Set<string>
}

export interface TypeScope {
  module: Module
  seen: ReadonlySet<string>
}

export interface Reference {
  path: string[]
  args: readonly ESTree.TSType[]
}

export const PASS_THROUGH_UTILITIES = new Set(['Readonly', 'Partial', 'Required', 'NonNullable'])

export const AMBIENT_LIBRARY_NAMESPACES = new Set(['React', 'JSX', 'astroHTML', 'svelteHTML'])

export const AMBIGUOUS_UTILITIES = new Set(['Readonly', 'Partial', 'Required'])

const PACKAGE_SPECIFIER = /^(?:@[\w.-]+\/)?\w[\w.-]*(?:\/|$)/

const NEEDS_EVALUATION: Record<string, string> = {
  TSMappedType: 'a mapped type',
  TSConditionalType: 'a conditional type',
  TSIndexedAccessType: 'an indexed access type',
  TSTypeQuery: 'a `typeof` type',
  TSTypeOperator: 'a type operator',
  TSImportType: 'an `import()` type',
  TSInferType: 'an `infer` type',
  TSThisType: 'a `this` type',
}

const NO_PROPS: Count = known([])

const NON_LITERAL_KEYS = 'its utility type has non-literal keys'

export function known(names: Iterable<string>): Count {
  return { kind: 'known', names: new Set(names) }
}

export function unknown(reason: string): Count {
  return { kind: 'unknown', reason }
}

export function knownNames(counts: Count[]): string[] {
  return counts.flatMap((count) => (count.kind === 'known' ? [...count.names] : []))
}

export function firstUnknown(counts: Count[]) {
  return counts.find((count) => count.kind === 'unknown')
}

// `A & B` and merged declarations: every part's props, deduplicated.
export function allOf(counts: Count[]): Count {
  return firstUnknown(counts) ?? known(knownNames(counts))
}

// `A | B`: the largest alternative.
export function largestOf(counts: Count[]): Count {
  const missing = firstUnknown(counts)
  if (missing !== undefined) return missing
  const sizes = counts.map((count) => (count.kind === 'known' ? count.names.size : 0))
  return counts[sizes.indexOf(Math.max(...sizes))] ?? NO_PROPS
}

export function importedName(specifier: ESTree.ImportDeclarationSpecifier) {
  if (specifier.type === 'ImportDefaultSpecifier') return 'default'
  if (specifier.type === 'ImportNamespaceSpecifier') return '*'
  const { imported } = specifier
  return imported.type === 'Identifier' ? imported.name : String(imported.value)
}

function addImports(module: Module, declaration: ESTree.ImportDeclaration) {
  for (const specifier of declaration.specifiers) {
    const binding = { source: declaration.source.value, imported: importedName(specifier) }
    module.imports.set(specifier.local.name, binding)
  }
}

function addImportEquals(module: Module, declaration: ESTree.TSImportEqualsDeclaration) {
  const reference = declaration.moduleReference
  if (reference.type !== 'TSExternalModuleReference') return
  module.imports.set(declaration.id.name, { source: reference.expression.value, imported: '*' })
}

function addTypeDeclaration(module: Module, declaration: TypeDeclaration) {
  const name = declaration.id.name
  module.types.set(name, [...(module.types.get(name) ?? []), declaration])
}

function addDeclaration(module: Module, node: ESTree.Node | null | undefined) {
  switch (node?.type) {
    case 'ImportDeclaration':
      return addImports(module, node)
    case 'TSImportEqualsDeclaration':
      return addImportEquals(module, node)
    case 'TSInterfaceDeclaration':
    case 'TSTypeAliasDeclaration':
      return addTypeDeclaration(module, node)
    case 'TSModuleDeclaration':
    case 'TSEnumDeclaration':
    case 'ClassDeclaration':
      if (node.id?.type === 'Identifier') module.otherTypes.add(node.id.name)
      return undefined
    default:
      return undefined
  }
}

export function collectModule(program: ESTree.Program): Module {
  const module: Module = { types: new Map(), imports: new Map(), otherTypes: new Set() }
  for (const statement of program.body) {
    const exported =
      statement.type === 'ExportNamedDeclaration' || statement.type === 'ExportDefaultDeclaration'
    addDeclaration(module, exported ? statement.declaration : statement)
  }
  return module
}

// A property name as written, so `p1`, `'p1'`, `['p1']` and `` [`p1`] `` are one prop.
export function keyName(key: ESTree.Node, computed: boolean): string {
  switch (key.type) {
    case 'Identifier':
      return computed ? `[${key.name}]` : key.name
    case 'Literal':
      return String(key.value)
    case 'TemplateLiteral':
      return key.expressions.length === 0 ? (key.quasis[0]?.value.cooked ?? '') : positionalKey(key)
    case 'UnaryExpression':
      return signedKey(key)
    default:
      return positionalKey(key)
  }
}

// `[-1]`: a signed number literal names one key.
function signedKey(key: ESTree.UnaryExpression) {
  const { argument } = key
  return argument.type === 'Literal'
    ? `${key.operator}${String(argument.value)}`
    : positionalKey(key)
}

// A computed key the rule cannot name: one prop, distinct from every other.
function positionalKey(key: ESTree.Node) {
  return `[@${key.start}]`
}

function memberNames(members: ESTree.TSSignature[]) {
  return members.flatMap((member) =>
    member.type === 'TSPropertySignature' || member.type === 'TSMethodSignature'
      ? [keyName(member.key, member.computed)]
      : [],
  )
}

export function countType(type: MaybeType, scope: TypeScope): Count {
  if (type == null) return NO_PROPS
  switch (type.type) {
    case 'TSTypeLiteral':
      return known(memberNames(type.members))
    case 'TSIntersectionType':
      return allOf(type.types.map((part) => countType(part, scope)))
    case 'TSUnionType':
      return largestOf(type.types.map((part) => countType(part, scope)))
    case 'TSParenthesizedType':
      return countType(type.typeAnnotation, scope)
    case 'TSTypeReference':
      return countReference(typeReference(type), scope)
    default:
      return countUnevaluated(type)
  }
}

// Why a syntactic type form cannot be counted without a type checker, if it cannot.
export function evaluationReason(type: ESTree.TSType): string | undefined {
  const what = NEEDS_EVALUATION[type.type]
  return what === undefined ? undefined : `its type is ${what}, which needs type evaluation`
}

function countUnevaluated(type: ESTree.TSType): Count {
  const reason = evaluationReason(type)
  return reason === undefined ? NO_PROPS : unknown(reason)
}

// `React.FC` -> ['React', 'FC'] for type names and `extends` expressions alike.
export function namePath(node: ESTree.Node): string[] {
  if (node.type === 'Identifier') return [node.name]
  if (node.type === 'TSQualifiedName') return [...namePath(node.left), node.right.name]
  if (node.type === 'MemberExpression' && !node.computed)
    return [...namePath(node.object), ...namePath(node.property)]
  return []
}

export function typeReference(type: ESTree.TSTypeReference): Reference {
  return { path: namePath(type.typeName), args: type.typeArguments?.params ?? [] }
}

export function heritageReference(heritage: ESTree.TSInterfaceHeritage): Reference {
  return { path: namePath(heritage.expression), args: heritage.typeArguments?.params ?? [] }
}

function isPackage(source: string) {
  return PACKAGE_SPECIFIER.test(source)
}

export function ambiguousUtility(name: string) {
  return `alias the imported \`${name}\` type to distinguish it from the TypeScript utility`
}

function countImport(name: string, binding: ImportBinding): Count {
  if (isPackage(binding.source)) return NO_PROPS
  return unknown(`\`${name}\` is imported from '${binding.source}'`)
}

function countReference(reference: Reference, scope: TypeScope): Count {
  const [root, ...rest] = reference.path
  if (root === undefined) return unknown('its type name is not a plain reference')
  if (rest.length > 0) return countQualified(root, reference.path.join('.'), scope)
  return countNamed(root, reference.args, scope)
}

// `NS.Props`: ambient library namespaces count 0; any other unbound root is opaque.
function countQualified(root: string, text: string, scope: TypeScope): Count {
  const binding = scope.module.imports.get(root)
  if (binding !== undefined) return countImport(text, binding)
  if (scope.module.otherTypes.has(root)) return unknown(`\`${text}\` is in a local namespace`)
  if (AMBIENT_LIBRARY_NAMESPACES.has(root)) return NO_PROPS
  return unknown(`\`${text}\` is in a namespace this module does not declare or import`)
}

export function countNamed(name: string, args: readonly ESTree.TSType[], scope: TypeScope): Count {
  const { module } = scope
  if (module.types.has(name)) return countLocal(name, scope)
  const binding = module.imports.get(name)
  if (binding !== undefined && AMBIGUOUS_UTILITIES.has(name)) return unknown(ambiguousUtility(name))
  if (binding !== undefined) return countImport(name, binding)
  if (module.otherTypes.has(name))
    return unknown(`\`${name}\` is a local class, enum, or namespace`)
  return countUtility(name, args, scope)
}

function countUtility(name: string, args: readonly ESTree.TSType[], scope: TypeScope): Count {
  const [first, second] = args
  if (PASS_THROUGH_UTILITIES.has(name)) return countType(first, scope)
  if (name === 'Record') return countRecord(keysOf(first))
  if (name === 'Pick') return filterProps(countType(first, scope), keysOf(second), true)
  if (name === 'Omit') return filterProps(countType(first, scope), keysOf(second), false)
  return unknown(`\`${name}\` is not declared in this module`)
}

// `undefined` keys are not all literal, so the props they select cannot be listed.
function countRecord(keys: string[] | undefined): Count {
  return keys === undefined ? unknown(NON_LITERAL_KEYS) : known(keys)
}

// Pick keeps the listed keys (listedKept true); Omit drops them.
function filterProps(base: Count, keys: string[] | undefined, listedKept: boolean): Count {
  if (keys === undefined) return unknown(NON_LITERAL_KEYS)
  if (base.kind === 'unknown') return base
  return known([...base.names].filter((name) => keys.includes(name) === listedKept))
}

function keysOf(type: MaybeType): string[] | undefined {
  switch (type?.type) {
    case 'TSStringKeyword':
    case 'TSNumberKeyword':
    case 'TSSymbolKeyword':
      return []
    case 'TSLiteralType':
      return type.literal.type === 'Literal' ? [String(type.literal.value)] : undefined
    case 'TSUnionType':
      return unionKeys(type.types.map(keysOf))
    default:
      return undefined
  }
}

function unionKeys(parts: (string[] | undefined)[]) {
  return parts.includes(undefined) ? undefined : parts.flatMap((part) => part ?? [])
}

function countLocal(name: string, scope: TypeScope): Count {
  if (scope.seen.has(name)) return NO_PROPS
  const inner = { module: scope.module, seen: new Set(scope.seen).add(name) }
  const declarations = scope.module.types.get(name) ?? []
  return allOf(declarations.map((declaration) => countDeclaration(declaration, inner)))
}

function countDeclaration(declaration: TypeDeclaration, scope: TypeScope): Count {
  if (declaration.type === 'TSTypeAliasDeclaration')
    return countType(declaration.typeAnnotation, scope)
  const inherited = declaration.extends.map((heritage) =>
    countReference(heritageReference(heritage), scope),
  )
  return allOf([known(memberNames(declaration.body.body)), ...inherited])
}

// The binding a parameter or declarator id names, past a default value.
function bindingOf(param: Param) {
  return param?.type === 'AssignmentPattern' ? param.left : param
}

export function destructuredNames(param: Param): Count {
  const binding = bindingOf(param)
  if (binding?.type !== 'ObjectPattern') return NO_PROPS
  return known(
    binding.properties.flatMap((property) =>
      property.type === 'Property' ? [keyName(property.key, property.computed)] : [],
    ),
  )
}

function annotationOf(param: Param): MaybeType {
  const binding = bindingOf(param)
  if (binding === null || binding === undefined || binding.type === 'TSParameterProperty')
    return undefined
  return binding.typeAnnotation?.typeAnnotation
}

// Destructured names and the annotated type, both evidence of the same props.
export function bindingEvidence(param: Param, scope: TypeScope): Count[] {
  return [destructuredNames(param), countType(annotationOf(param), scope)]
}
