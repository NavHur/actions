// Svelte and Astro components, in the script block the framework's own parser identifies.

import { createRequire } from 'node:module'
import { join } from 'node:path'
import type { Context, ESTree } from 'vite-plus/lint/plugins'
import { addFileCandidate, type Checker } from './candidates.ts'
import { unwrapValue } from './react-components.ts'
import { bindingEvidence, countNamed, destructuredNames, known, namePath } from './prop-count.ts'

interface ComponentScript {
  start: number
  text: string
}

function isRunesProps(node: ESTree.VariableDeclarator) {
  const init = node.init
  return (
    init?.type === 'CallExpression' &&
    init.callee.type === 'Identifier' &&
    init.callee.name === '$props'
  )
}

function declaredNames(context: Context, nodes: ESTree.Node[]) {
  return nodes.flatMap((node) =>
    context.sourceCode.getDeclaredVariables(node).map((variable) => variable.name),
  )
}

// Svelte 4 props: `export let` names, and `let` names in an `export { ... }` list.
function exportedLetNames(program: ESTree.Program, context: Context) {
  const lets = program.body.flatMap((statement) => {
    const declaration =
      statement.type === 'ExportNamedDeclaration' ? statement.declaration : statement
    return declaration?.type === 'VariableDeclaration' && declaration.kind === 'let'
      ? [declaration]
      : []
  })
  const letNames = new Set(declaredNames(context, lets))
  const exported = program.body.flatMap((statement) => exportedLets(statement, letNames))
  const direct = lets.filter((declaration) => declaration.parent?.type === 'ExportNamedDeclaration')
  return [...declaredNames(context, direct), ...exported]
}

function exportedLets(statement: ESTree.Statement, letNames: ReadonlySet<string>) {
  if (statement.type !== 'ExportNamedDeclaration' || statement.declaration || statement.source)
    return []
  return statement.specifiers.flatMap((specifier) => {
    const local = namePath(specifier.local)[0] ?? ''
    return letNames.has(local) ? [namePath(specifier.exported)[0] ?? local] : []
  })
}

export function svelteVisitor(checker: Checker) {
  return {
    VariableDeclarator(node: ESTree.VariableDeclarator) {
      if (isRunesProps(node))
        addFileCandidate(checker, node, bindingEvidence(node.id, checker.scope))
    },
    'Program:exit'(program: ESTree.Program) {
      const names = exportedLetNames(program, checker.context)
      const [first] = program.body
      if (names.length > 0 && first !== undefined) addFileCandidate(checker, first, [known(names)])
    },
  }
}

function isAstroProps(init: ESTree.Expression | null) {
  const node = init === null ? null : unwrapValue(init).value
  if (node?.type !== 'MemberExpression' || node.computed) return false
  return (
    node.object.type === 'Identifier' &&
    node.object.name === 'Astro' &&
    namePath(node.property)[0] === 'props'
  )
}

export function astroVisitor(checker: Checker) {
  return {
    Program(program: ESTree.Program) {
      const { module } = checker.scope
      const [declared] = module.types.get('Props') ?? []
      // Since oxlint 1.94 the Program spans from offset 0, the frontmatter's blanked fence; its first statement does not.
      const anchor = declared ?? program.body[0] ?? program
      if (declared !== undefined || module.imports.has('Props'))
        addFileCandidate(checker, anchor, [countNamed('Props', [], checker.scope)])
    },
    VariableDeclarator(node: ESTree.VariableDeclarator) {
      if (isAstroProps(node.init)) addFileCandidate(checker, node, [destructuredNames(node.id)])
    },
  }
}

interface SvelteRoot {
  instance?: { content: { start: number; end: number } } | null
}

interface AstroNode {
  type?: string
  start?: number
  end?: number
  [key: string]: unknown
}

function isMissingModule(error: unknown) {
  const code = (error as { code?: string } | null)?.code
  return code === 'MODULE_NOT_FOUND' || code === 'ERR_PACKAGE_PATH_NOT_EXPORTED'
}

function requireOptional(require: NodeJS.Require, specifier: string): unknown {
  let resolved: string
  try {
    resolved = require.resolve(specifier)
  } catch (error) {
    if (isMissingModule(error)) return undefined
    throw error
  }
  return require(resolved)
}

function frameworkParser(require: NodeJS.Require, specifier: string, via: string) {
  const framework = requireOptional(require, `${via}/package.json`)
  if (framework === undefined) return undefined
  return requireOptional(createRequire(require.resolve(`${via}/package.json`)), specifier)
}

export class MissingProjectParser extends Error {}

// The project's own parser, from its root or through the framework package that ships it.
export function projectParser<T>(context: Pick<Context, 'cwd'>, specifier: string, via: string): T {
  const require = createRequire(join(context.cwd, 'package.json'))
  const parser = requireOptional(require, specifier) ?? frameworkParser(require, specifier, via)
  if (parser === undefined)
    throw new MissingProjectParser(`max-props needs ${specifier} to find component scripts; install ${via}.`)
  return parser as T
}

export function svelteScript(
  source: string,
  context: Pick<Context, 'cwd'>,
): ComponentScript | undefined {
  const { parse } = projectParser<{ parse(source: string): SvelteRoot }>(
    context,
    'svelte/compiler',
    'svelte',
  )
  const range = parse(source).instance?.content
  if (!range) return undefined
  // The Svelte parser drops one leading byte-order mark and reports offsets without it.
  const bom = source.startsWith('\uFEFF') ? 1 : 0
  const [start, end] = [range.start + bom, range.end + bom]
  if (start < 0 || end < start || end > source.length)
    throw new Error('max-props: invalid parsed Svelte instance script range')
  return { start, text: source.slice(start, end) }
}

interface AstroParse {
  ast: AstroNode
  diagnostics: { severity: string; text: string; labels?: { line: number; column: number }[] }[]
}

// The parsed Astro tree, or the parser's own errors with their locations.
export function parseAstro(source: string, context: Pick<Context, 'cwd'>): AstroNode {
  const { parse } = projectParser<{ parse(source: string): AstroParse }>(
    context,
    '@astrojs/compiler-rs',
    'astro',
  )
  const { ast, diagnostics } = parse(source)
  const errors = diagnostics.filter((diagnostic) => diagnostic.severity === 'error')
  if (errors.length > 0)
    throw new Error(
      errors
        .map((error) => {
          const [label] = error.labels ?? []
          return label ? `${error.text} (${label.line}:${label.column})` : error.text
        })
        .join('\n'),
    )
  return ast
}

export function astroScript(
  source: string,
  context: Pick<Context, 'cwd'>,
): ComponentScript | undefined {
  const ast = parseAstro(source, context)
  const frontmatter = ast.frontmatter as AstroNode | null | undefined
  if (!frontmatter?.end) return undefined
  const fenced = source.slice(frontmatter.start, frontmatter.end)
  const opening = fenced.indexOf('---')
  const closing = fenced.lastIndexOf('---')
  if (opening < 0 || closing <= opening)
    throw new Error('max-props: invalid parsed Astro frontmatter range')
  return {
    start: (frontmatter.start ?? 0) + opening + 3,
    text: fenced.slice(opening + 3, closing),
  }
}
