// Canonical source: NavHur/actions oxlint-rules/max-props/max-props.ts.
// Edit there; regenerate max-props.mjs with build.mjs (see README.md).

import type { Context, ESTree, CreateRule } from 'vite-plus/lint/plugins'
import { verdictMessage, type Checker } from './candidates.ts'
import {
  astroScript,
  astroVisitor,
  MissingProjectParser,
  parseAstro,
  projectParser,
  svelteScript,
  svelteVisitor,
} from './framework-components.ts'
import { collectModule, type Module } from './prop-count.ts'
import { reactVisitor } from './react-components.ts'

const DEFAULT_MAXIMUM = 8

function configuredOptions(context: Context) {
  const [options] = context.options
  return typeof options === 'object' && options !== null && !Array.isArray(options) ? options : {}
}

function visitorFor(checker: Checker): ReturnType<CreateRule['create']> {
  const { context } = checker
  const { filename } = context
  const { framework } = configuredOptions(context)
  if (framework === 'svelte') return svelteVisitor(checker)
  if (framework === 'astro') return astroVisitor(checker)
  if (/\.[jt]sx$/.test(filename)) return reactVisitor(checker)
  return {}
}

const maxProps: CreateRule = {
  meta: {
    type: 'suggestion',
    docs: { description: 'Limit the application-defined props of each UI component.' },
    schema: [
      {
        type: 'object',
        properties: {
          max: { type: 'integer', minimum: 0 },
          framework: { enum: ['svelte', 'astro'] },
        },
        additionalProperties: false,
      },
    ],
  },
  create(context) {
    const options = configuredOptions(context)
    const max = typeof options.max === 'number' ? options.max : DEFAULT_MAXIMUM
    const empty: Module = { types: new Map(), imports: new Map(), otherTypes: new Set() }
    const checker: Checker = {
      context,
      scope: { module: empty, seen: new Set() },
      candidates: new Map(),
      typeQueries: new Set(),
    }
    const visitor = visitorFor(checker)
    return {
      ...visitor,
      Program(program: ESTree.Program) {
        checker.scope = { module: collectModule(program), seen: new Set() }
        checker.candidates = new Map()
        visitor.Program?.(program)
      },
      'Program:exit'(program: ESTree.Program) {
        visitor['Program:exit']?.(program)
        for (const candidate of checker.candidates.values()) {
          const message = verdictMessage(candidate, max)
          if (message !== undefined) context.report({ node: candidate.node, message })
        }
      },
    }
  },
}

const plugin = {
  meta: { name: 'props' },
  rules: { 'max-props': maxProps },
}
export default plugin
export { maxProps, MissingProjectParser, parseAstro, projectParser, svelteScript, astroScript }
