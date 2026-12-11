// Adopted from NavHur/slopsubs scripts/lint/max-props.react-namespace.fixtures.mjs (2026-12-04), less verbatim
// duplicates. Shapes the README's rulings report as unknown, and ruling 5's aliases, are exact reports.
import { members, names } from './fixture-sources.mjs'

// test.mjs expects 0 reports at n=8 and 1 at n=9.
export const boundaryForms = {
  'react-binding-ambient-named-type.tsx': (n) =>
    `import type { ReactNode as React } from "react"
export type Renderable = React
interface CardProps { ${members(names(n))} }
export const Card: React.FC<CardProps> = () => null`,
  'react-memo-ambient-named-type.tsx': (n) =>
    `import { memo, type ReactNode as React } from "react"
export type Renderable = React
interface CardProps { ${members(names(n))} }
export const Card = memo<React.FC<CardProps>>(() => null)`,
  'react-binding-ambient-named-value.tsx': (n) =>
    `import { useState as React } from "react"
export const useCounter = React
interface CardProps { ${members(names(n))} }
export const Card: React.FC<CardProps> = () => null`,
  'react-memo-ambient-named-value.tsx': (n) =>
    `import { memo, useState as React } from "react"
export const useCounter = React
interface CardProps { ${members(names(n))} }
export const Card = memo<React.FC<CardProps>>(() => null)`,
  'react-binding-ambient-value.tsx': (n) =>
    `export const React = 1\ninterface CardProps { ${members(names(n))} }\nexport const Card: React.FC<CardProps> = () => null`,
  'react-memo-ambient-value.tsx': (n) =>
    `export const React = 1\nimport { memo } from "react"\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<React.FC<CardProps>>(() => null)`,
  'react-binding-ambient-type.tsx': (n) =>
    `export type React = string\ninterface CardProps { ${members(names(n))} }\nexport const Card: React.FC<CardProps> = () => null`,
  'react-memo-ambient-type.tsx': (n) =>
    `export type React = string\nimport { memo } from "react"\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<React.FC<CardProps>>(() => null)`,
  'react-binding-exported-equals-alias.tsx': (n) =>
    `export import type R = require('react')\ninterface CardProps { ${members(names(n))} }\nexport const Card: R.FC<CardProps> = () => null`,
  'react-memo-exported-equals-alias.tsx': (n) =>
    `export import type R = require('react')\nimport { memo } from "react"\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<R.FC<CardProps>>(() => null)`,
  'react-binding-exported-equals-react.tsx': (n) =>
    `export import type React = require('react')\ninterface CardProps { ${members(names(n))} }\nexport const Card: React.FC<CardProps> = () => null`,
  'react-memo-exported-equals-react.tsx': (n) =>
    `export import type React = require('react')\nimport { memo } from "react"\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<React.FC<CardProps>>(() => null)`,
  'react-binding-named-default-fc.tsx': (n) =>
    `import type { default as R } from 'react'\ninterface CardProps { ${members(names(n))} }\nexport const Card: R.FC<CardProps> = props => <div>{props.p1}</div>`,
  'react-memo-named-default-fc.tsx': (n) =>
    `import type { default as R } from 'react'\nimport { memo } from 'react'\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<R.FC<CardProps>>(() => <div />)`,
  'react-binding-import-equals-fc.tsx': (n) =>
    `import type R = require('react')\ninterface CardProps { ${members(names(n))} }\nexport const Card: R.FC<CardProps> = props => <div>{props.p1}</div>`,
  'react-memo-import-equals-fc.tsx': (n) =>
    `import type R = require('react')\nimport { memo } from 'react'\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<R.FC<CardProps>>(() => <div />)`,
  'react-binding-ambient-fc.tsx': (n) =>
    `interface CardProps { ${members(names(n))} }\nexport const Card: React.FC<CardProps> = props => <div>{props.p1}</div>`,
  'react-memo-ambient-fc.tsx': (n) =>
    `import { memo } from 'react'\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<React.FC<CardProps>>(() => <div />)`,
  'react-namespace-fc-inheritance.tsx': (n) =>
    `import type * as R from "react"\ninterface Renderer extends R.FC<{ ${members(names(n))} }> {}\nexport const Card: Renderer = () => null`,
}

// Shapes the rule must never report.
export const neverReported = {
  'foreign-component.ts': 'export type FC<T> = (props: { value: T }) => null',
  'foreign-react.tsx': `import { memo } from "react"\nimport type * as React from './foreign-component'\ntype Data = { ${members(names(9))} }\nexport const Card: React.FC<Data> = () => null\nexport const Tile = memo<React.FC<Data>>(() => null)`,
  'foreign-react-exported-equals.tsx': `import { memo } from "react"\nexport import type React = require('./foreign-component')\ntype Data = { ${members(names(9))} }\nexport const Card: React.FC<Data> = () => null\nexport const Tile = memo<React.FC<Data>>(() => null)`,
  'foreign-react-equals.tsx': `import { memo } from "react"\nimport type React = require('./foreign-component')\ntype Data = { ${members(names(9))} }\nexport const Card: React.FC<Data> = () => null\nexport const Tile = memo<React.FC<Data>>(() => null)`,
  'model.ts': 'export interface FC<T> { value: T }',
  'unrelated-namespace-fc.tsx': `import { memo } from 'react'\nimport type * as Models from './model'\ntype Data = { ${members(names(9))} }\ninterface Props extends Models.FC<Data> {}\nexport const Card = memo<Props>(props => <div>{props.value.p1}</div>)`,
  'unrelated-named-fc.tsx': `import { memo } from 'react'\nimport type { FC } from './model'\ntype Data = { ${members(names(9))} }\ninterface Props extends FC<Data> {}\nexport const Card = memo<Props>(props => <div>{props.value.p1}</div>)`,
}

// file -> [source, ...one expected message substring per report]
export const exactReports = {
  'local-react.tsx': [
    `import { memo } from "react"\nnamespace React { export type FC<T> = (props: { value: T }) => null }\ntype Data = { ${members(names(9))} }\nexport const Card: React.FC<Data> = () => null\nexport const Tile = memo<React.FC<Data>>(() => null)`,
    'Component `Card` has props this rule cannot count: `React` is not a resolved',
    'Component `Tile` has props this rule cannot count: `React` is not a resolved',
  ],
}
