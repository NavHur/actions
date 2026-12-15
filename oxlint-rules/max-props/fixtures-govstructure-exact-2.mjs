// Adopted from NavHur/govstructure (2ca22ce), less entries the other tables hold:
//   tools/oxlint-plugin/max-props-fixtures.js
//   tools/oxlint-plugin/react-props-fixtures.js
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, members, names, reporting } from './fixture-sources.mjs'

const discriminatedElement =
  "({ kind: 'element'; key: string; type: string; props: unknown } | { kind: 'error'; reason: string })"

const elementKind = "{ kind: 'element' }"

const discriminatedIterator =
  "({ kind: 'iterator'; next(): IteratorResult<string> } | { kind: 'error'; reason: string })"

const iteratorKind = "{ kind: 'iterator' }"

const narrowedIterator = `${discriminatedIterator} & ${iteratorKind}`

const repeatedChoice = Array.from({ length: 5 }, (_, i) => {
  const previous = i === 0 ? 'Choice' : `Layer${i - 1}`
  return `type Layer${i} = ${previous} & ${previous}`
}).join('\n')

const narrowedElements = {
  'discriminant-wide-first': `${discriminatedElement} & ${elementKind}`,
  'discriminant-narrow-first': `${elementKind} & ${discriminatedElement}`,
  'readonly-discriminant': `Readonly<${discriminatedElement} & ${elementKind}>`,
  'discriminant-alias': `${discriminatedElement} & { kind: ElementKind }
type ElementKind = 'element'`,
  'discriminant-optional': `${discriminatedElement} & { kind?: 'element' }`,
  'discriminant-template': `${discriminatedElement} & { kind: \`element\` }`,
  'discriminant-numeric-key': `${discriminatedElement.replaceAll('kind:', '1:')} & { '1': 'element' }`,
  'discriminant-computed-string-key': `${discriminatedElement} & { ['kind']: 'element' }`,
  'discriminant-computed-numeric-key': `${discriminatedElement.replaceAll('kind:', '1:')} & { [1]: 'element' }`,
  'discriminant-negative-number': `${discriminatedElement.replace("'element'", '-1').replace("'error'", '-2')} & { kind: -1 }`,
  'discriminant-positive-number': `${discriminatedElement.replace("'element'", '1').replace("'error'", '2')} & { kind: 1 }`,
  'nullish-intersection-iterator':
    '{ [Symbol.iterator](): ({ next(): IteratorResult<string> } | null | undefined) & { label: string } }',
  'unresolved-intersection-iterator':
    '{ [Symbol.iterator](): ({ next(): IteratorResult<string> } | Iterator<string>) & { label: string } }',
  'readonly-discriminant-iterator': `{ [Symbol.iterator](): Readonly<${narrowedIterator}> }`,
  'direct-discriminant-iterator': `{ [Symbol.iterator](): ${narrowedIterator} }`,
  'reverse-discriminant-iterator': `{ [Symbol.iterator](): ${iteratorKind} & ${discriminatedIterator} }`,
  'alias-discriminant-iterator': `{ [Symbol.iterator](): Narrowed }
type Narrowed = ${narrowedIterator}`,
  'function-discriminant-iterator': `{ [Symbol.iterator]: () => ${narrowedIterator} }`,
  'call-record-discriminant-iterator': `{ [Symbol.iterator]: { (): ${narrowedIterator} } }`,
  'repeated-intersection-base': `{ key: string; type: string; props: unknown } & Layer4
type Choice = { left?: string } | { right?: string }
${repeatedChoice}`,

  'optional-iterator-wide-first':
    '{ [Symbol.iterator]: (() => number) | (() => Iterator<string>) } & { [Symbol.iterator]?: () => Iterator<string> }',
  'optional-iterator-narrow-first':
    '{ [Symbol.iterator]?: () => Iterator<string> } & { [Symbol.iterator]: (() => number) | (() => Iterator<string>) }',
  'callable-record-iterator': '{ [Symbol.iterator]: { (): { next(): IteratorResult<string> } } }',

  'readonly-string-element': '{ key: string; type: Readonly<string>; props: unknown }',
  'readonly-named-iterator':
    '{ [Symbol.iterator](): Readonly<{ next(): IteratorResult<string> }> }',
  'readonly-union-named-iterator':
    '{ [Symbol.iterator](): Readonly<{ next(): IteratorResult<string>; name: string } | { next(): IteratorResult<string>; title: string }> }',
  'template-element': '{ key: string; type: `div`; props: unknown }',
  'template-key': '{ key: `item`; type: string; props: unknown }',
  'optional-wide-first':
    '{ key: string | number; type: string; props: unknown } & { key?: string }',
  'optional-narrow-first':
    '{ key?: string } & { key: string | number; type: string; props: unknown }',
  'callable-record-element':
    '{ key: string; type: { (): React.ReactNode; name: string }; props: unknown }',
  'wide-first': '{ key: string | number; type: string; props: unknown } & { key: string }',
  'narrow-first': '{ key: string } & { key: string | number; type: string; props: unknown }',
}

export const exactReports = {
  ...reporting(
    Object.fromEntries(
      Object.entries(narrowedElements).map(([name, result]) => [
        `react-memo-static-${name}.tsx`,
        `${IMPORT_REACT}\ntype Result = ${result}\ndeclare const result: Result\ntype Callable = { (props: { p1: string }): Result; ${members(names(9))} }\nexport const Card = memo<Callable>(() => result)`,
      ]),
    ),
    'does not return a React element type',
  ),
}
