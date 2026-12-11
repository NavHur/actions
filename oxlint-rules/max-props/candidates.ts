// Components found in a file, with every piece of evidence about their props, and the verdict.

import { basename } from 'node:path'
import type { Context, ESTree } from 'vite-plus/lint/plugins'
import { firstUnknown, knownNames, type Count, type TypeScope } from './prop-count.ts'

interface Candidate {
  name: string
  node: ESTree.Node
  evidence: Count[]
  maybeComponent: boolean
}

export interface Checker {
  context: Context
  scope: TypeScope
  candidates: Map<ESTree.Node, Candidate>
  typeQueries: ReadonlySet<ESTree.TSTypeQuery>
}

export function addCandidate(checker: Checker, key: ESTree.Node, candidate: Candidate) {
  const existing = checker.candidates.get(key)
  if (existing === undefined) checker.candidates.set(key, candidate)
  else existing.evidence.push(...candidate.evidence)
}

export function fileStem(filename: string) {
  return basename(filename).replace(/\.[^.]*$/, '')
}

export function addFileCandidate(checker: Checker, node: ESTree.Node, evidence: Count[]) {
  const name = basename(checker.context.filename)
  const [first] = checker.candidates.values()
  if (first === undefined)
    checker.candidates.set(node, { name, node, evidence, maybeComponent: false })
  else first.evidence.push(...evidence)
}

// A count above the limit wins over an unknown part; an unknown part is reported, not passed.
export function verdictMessage(candidate: Candidate, max: number): string | undefined {
  const names = new Set(knownNames(candidate.evidence))
  const subject = `Component \`${candidate.name}\``
  const hedge = candidate.maybeComponent
    ? ' (if it is not a component, give it a lowercase name)'
    : ''
  if (names.size > max)
    return `${subject} has ${names.size} application-defined props, above the limit of ${max}${hedge}.`
  const missing = firstUnknown(candidate.evidence)
  if (missing?.kind !== 'unknown') return undefined
  return `${subject} has props this rule cannot count: ${missing.reason}${hedge}.`
}
