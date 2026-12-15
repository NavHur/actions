// Adopted from NavHur/govstructure (2ca22ce), less entries the other tables hold:
//   tools/oxlint-plugin/max-props-fixtures.js
//   tools/oxlint-plugin/react-props-fixtures.js
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, members, names, reporting } from './fixture-sources.mjs'

const plainResults = {
  'numeric-promise': 'type Result = { then: number; catch: number; finally: number }',
  'numeric-key-alias':
    'type Key = number; type Result = { key: Key; type: string; props: unknown }',
  'numeric-element-type': 'type Result = { key: string; type: number; props: unknown }',
  'numeric-iterator-alias': 'type N = number; type Result = { [Symbol.iterator](): N }',
  'numeric-iterator-property': 'type Result = { [Symbol.iterator]: number }',
  'numeric-iterator-function': 'type Result = { [Symbol.iterator]: () => number }',
  'record-promise-alias':
    'type Field = { name: string }; type Result = { then: Field; catch: Field; finally: Field }',
  'record-promise-interface':
    'interface Field { name: string }; type Result = { then: Field; catch: Field; finally: Field }',
  'record-element': 'type Result = { key: string; type: { name: string }; props: unknown }',
  'record-iterator-property': 'type Result = { [Symbol.iterator]: { name: string } }',
  'record-iterator-result':
    'type Result = { [Symbol.iterator](): { done: boolean; value: string } }',
  'construct-record-promise':
    'type Field = { new(): object }; type Result = { then: Field; catch: Field; finally: Field }',
  'construct-record-iterator':
    'type Field = { new(): object }; type Result = { [Symbol.iterator]: Field }',
  'construct-record-next':
    'type Field = { new(): object }; type Result = { [Symbol.iterator](): { next: Field } }',
  'invalid-call-record-iterator':
    'type Field = { (): { done: boolean; value: string }; name: string }; type Result = { [Symbol.iterator]: Field }',
  'invalid-call-interface-iterator':
    'interface Field { (): { done: boolean; value: string }; name: string }; type Result = { [Symbol.iterator]: Field }',
  'invalid-function-iterator':
    'type Result = { [Symbol.iterator]: () => { done: boolean; value: string } }',
  'readonly-call-record-element':
    'type Result = { key: string; type: Readonly<{ (): React.ReactNode; name: string }>; props: unknown }',
  'readonly-call-record-promise':
    'type Field = Readonly<{ (): object; name: string }>; type Result = { then: Field; catch: Field; finally: Field }',
  'readonly-call-record-iterator':
    'type Field = Readonly<{ (): Iterator<string>; name: string }>; type Result = { [Symbol.iterator]: Field }',
  'readonly-function-element':
    'type Result = { key: string; type: Readonly<() => React.ReactNode>; props: unknown }',
  'readonly-function-promise':
    'type Field = Readonly<() => object>; type Result = { then: Field; catch: Field; finally: Field }',
  'readonly-function-iterator':
    'type Result = { [Symbol.iterator]: Readonly<() => Iterator<string>> }',
  'readonly-function-next':
    'type Result = { [Symbol.iterator](): { next: Readonly<() => IteratorResult<string>> } }',
  'readonly-constructor-element':
    'type Result = { key: string; type: Readonly<new () => React.Component>; props: unknown }',
  'readonly-intersection-element':
    'type Field = (() => React.ReactNode) & { name: string }; type Result = { key: string; type: Readonly<Field>; props: unknown }',
  'readonly-union-element':
    'type Field = { (): React.ReactNode; name: string } | { (): React.ReactNode; title: string }; type Result = { key: string; type: Readonly<Field>; props: unknown }',
  'readonly-union-iterator':
    'type Field = { (): Iterator<string>; name: string } | { (): Iterator<string>; title: string }; type Result = { [Symbol.iterator]: Readonly<Field> }',
  'readonly-union-split-iterator-result':
    'type Field = { next(): IteratorResult<string> } | { name: string }; type Result = { [Symbol.iterator](): Readonly<Field> }',
  'intersected-possible-error':
    "type Result = ({ kind: 'element'; key: string; type: string; props: unknown } | { kind: 'error'; reason: string }) & { label: string }",
  'optional-discriminant-possible-error':
    "type Result = ({ kind?: 'element'; key: string; type: string; props: unknown } | { kind?: 'error'; reason: string }) & { kind?: 'element' }",
  'iterator-possible-error':
    "type Result = { [Symbol.iterator](): ({ kind: 'iterator'; next(): IteratorResult<string> } | { kind: 'error'; reason: string }) & { label: string } }",
  'mixed-number-iterator':
    'type Result = { [Symbol.iterator](): ({ next(): IteratorResult<string> } | number) & { label: string } }',
  'mixed-string-iterator':
    'type Result = { [Symbol.iterator](): ({ next(): IteratorResult<string> } | string) & { label: string } }',
  'mixed-boolean-iterator':
    'type Result = { [Symbol.iterator](): ({ next(): IteratorResult<string> } | boolean) & { label: string } }',
  'mixed-literal-iterator':
    'type Result = { [Symbol.iterator](): ({ next(): IteratorResult<string> } | 1) & { label: string } }',
  'reverse-mixed-number-iterator':
    'type Result = { [Symbol.iterator](): { label: string } & ({ next(): IteratorResult<string> } | number) }',
  'alias-mixed-number-iterator':
    'type N = number; type Result = { [Symbol.iterator](): ({ next(): IteratorResult<string> } | N) & { label: string } }',
  'factory-mixed-number-iterator':
    'type Result = { [Symbol.iterator]: () => ({ next(): IteratorResult<string> } | number) & { label: string } }',
  'direct-number-union-iterator':
    'type Result = { [Symbol.iterator](): { next(): IteratorResult<string> } | number }',
  'number-intersection-iterator':
    'type Result = { [Symbol.iterator](): number & { label: string } }',
  'direct-union-record': 'type Result = { success: boolean } | { message: string }',
  'readonly-union-record':
    'type R = { success: boolean } | { message: string }; type Result = Readonly<R>',
  'direct-record': 'type Result = { success: boolean }',
  'readonly-record': 'type R = { success: boolean }; type Result = Readonly<R>',
  'readonly-heritage-record':
    'type R = { success: boolean }; interface Result extends Readonly<R> {}',
}

export const exactForms = {
  ...reporting(
    Object.fromEntries(
      Object.entries(plainResults).map(([name, declaration]) => [
        `react-memo-${name}.tsx`,
        (n) =>
          `${IMPORT_REACT}\n${declaration}\ntype Props = { (event: string): Result; ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
      ]),
    ),
    'does not return a React element type',
  ),
}
