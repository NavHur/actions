// A one-time `--fix` rule for adopting `func-style: declaration`: it rewrites `const f = () => {}`
// and `const f = function () {}` as `function f() {}`, and says why it leaves the ones it can't.
const BLOCKERS = {
  annotated: 'its type annotation would be lost. Type the parameters and return value instead',
  mutable: '`let` or `var` can be reassigned',
  grouped: 'it shares a statement with other declarations',
  nested: 'it is not directly in a module or function body. Move the function to the function or module root',
  selfName: 'the function expression has another name',
  written: 'the binding is reassigned',
  inferred: 'preserve the inferred return type when converting this body with a throw',
  lexical: 'the arrow function uses the `this`, `arguments`, `super` or `new.target` around it',
  comment: 'a comment would be lost',
  throws: 'it only throws, so a declaration would return `void`, not `never`. Add `: never`',
}

const DECLARATION_PARENTS = new Set([
  'Program',
  'StaticBlock',
  'TSModuleBlock',
  'ExportNamedDeclaration',
])

const FUNCTION_TYPES = new Set(['ArrowFunctionExpression', 'FunctionExpression'])

const OWN_THIS = new Set(['FunctionExpression', 'FunctionDeclaration', 'StaticBlock'])

function ownsThis(parent, child) {
  return OWN_THIS.has(parent.type) || (parent.type === 'PropertyDefinition' && parent.value === child)
}

// A block that is not a function body would hold an inner declaration.
function isNested({ type, parent }) {
  if (type === 'BlockStatement') return !/Function/.test(parent.type)
  return !DECLARATION_PARENTS.has(type)
}

function markArrows(node, borrowing) {
  for (let parent = node.parent; parent && !ownsThis(parent, node); parent = parent.parent) {
    node = parent
    if (parent.type === 'ArrowFunctionExpression') borrowing.add(parent)
  }
}

// The arrow that ends the head, the last `=>` before the body: the body may be parenthesized.
function arrowToken(sourceCode, body) {
  let token = sourceCode.getTokenBefore(body)
  while (token.value !== '=>') token = sourceCode.getTokenBefore(token)
  return token
}

// Where a function expression's type parameters, or else its parameters, start.
function signatureStart(sourceCode, init) {
  let token = sourceCode.getFirstToken(init)
  while (token.value !== '(' && token.value !== '<') token = sourceCode.getTokenAfter(token)
  return token.range[0]
}

// The range of each part of the function that the rewrite copies.
function keptRanges(sourceCode, init) {
  if (init.type === 'FunctionExpression')
    return [[signatureStart(sourceCode, init), init.range[1]]]
  const start = sourceCode.getFirstToken(init, { skip: init.async ? 1 : 0 }).range[0]
  return [[start, arrowToken(sourceCode, init.body).range[0]], init.body.range]
}

function losesComment(sourceCode, declaration, init) {
  const kept = keptRanges(sourceCode, init)
  return sourceCode
    .getCommentsInside(declaration)
    .some(({ range }) => !kept.some(([start, end]) => range[0] >= start && range[1] <= end))
}

function reassigned(sourceCode, declarator) {
  return sourceCode.getDeclaredVariables(declarator).some(
    variable => variable.references.some(ref => ref.isWrite() && !ref.init),
  )
}

function throwReason(init, throwing) {
  if (init.returnType || !throwing.has(init)) return
  if (init.body.type !== 'BlockStatement') return 'inferred'
  const statements = init.body.body
  if (!init.async && !init.generator && statements.length === 1 && statements[0].type === 'ThrowStatement')
    return 'throws'
  return 'inferred'
}

function markThrow(node, throwing) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (parent.type === 'FunctionDeclaration') return
    if (FUNCTION_TYPES.has(parent.type)) {
      throwing.add(parent)
      return
    }
  }
}

function blocker(sourceCode, declaration, declarator, { borrowing, throwing }) {
  const { id, init } = declarator
  const checks = {
    annotated: () => Boolean(id.typeAnnotation),
    mutable: () => declaration.kind !== 'const',
    grouped: () => declaration.declarations.length > 1,
    nested: () => isNested(declaration.parent),
    selfName: () => init.id && init.id.name !== id.name,
    written: () => reassigned(sourceCode, declarator),
    lexical: () => borrowing.has(init),
    comment: () => losesComment(sourceCode, declaration, init),
  }
  return Object.keys(checks).find((name) => checks[name]()) ?? throwReason(init, throwing)
}

function declarationText(sourceCode, { id, init }) {
  const text = ([start, end]) => sourceCode.text.slice(start, end)
  const prefix = init.async ? 'async ' : ''
  const ranges = keptRanges(sourceCode, init)
  if (init.type === 'FunctionExpression') {
    const star = init.generator ? '*' : ''
    return `${prefix}function${star} ${id.name}${text(ranges[0])}`
  }
  const [headRange, bodyRange] = ranges
  let head = text(headRange).trimEnd()
  if (!/^[<(]/.test(head)) head = `(${head})`
  const body = text(bodyRange)
  const block = init.body.type === 'BlockStatement' ? body : `{\n  return ${wrapped(init.body, body)}\n}`
  return `${prefix}function ${id.name}${head} ${block}`
}

function wrapped(node, body) {
  return node.type === 'SequenceExpression' ? `(${body})` : body
}

function isFunctionDeclarator({ id, init }) {
  return id.type === 'Identifier' && Boolean(init) && FUNCTION_TYPES.has(init.type)
}

function report(context, declarator, facts) {
  const { sourceCode } = context
  const declaration = declarator.parent
  const reason = blocker(sourceCode, declaration, declarator, facts)
  const message = `\`${declarator.id.name}\` can be a function declaration.`
  context.report({
    node: declarator,
    message: reason ? `Convert \`${declarator.id.name}\` by hand: ${BLOCKERS[reason]}.` : message,
    fix: reason
      ? null
      : (fixer) => fixer.replaceText(declaration, declarationText(sourceCode, declarator)),
  })
}

const funcStyleRule = {
  meta: { fixable: 'code' },
  create(context) {
    const { sourceCode } = context
    const found = []
    // Arrows that read something from the scope around them that a function would redefine.
    const borrowing = new Set()
    const throwing = new Set()
    return {
      ThisExpression: (node) => markArrows(node, borrowing),
      Super: (node) => markArrows(node, borrowing),
      'JSXMemberExpression > JSXIdentifier.object[name="this"]': (node) => markArrows(node, borrowing),
      ThrowStatement: (node) => markThrow(node, throwing),
      'MetaProperty[meta.name="new"]': (node) => markArrows(node, borrowing),
      'Identifier[name="arguments"]'(node) {
        const scope = sourceCode.getScope(node)
        if (scope.references.some(ref => ref.identifier === node)) markArrows(node, borrowing)
      },
      VariableDeclarator(node) {
        if (isFunctionDeclarator(node)) found.push(node)
      },
      'Program:exit': () => found.forEach(node => report(context, node, { borrowing, throwing })),
    }
  },
}

export default { meta: { name: 'codemod' }, rules: { 'func-style': funcStyleRule } }
