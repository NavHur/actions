// A one-time `--fix` rule for adopting `func-style: declaration`: it rewrites `const f = () => {}`
// and `const f = function () {}` as `function f() {}`, and says why it leaves the ones it can't.
const BLOCKERS = {
  annotated: 'its type annotation would be lost. Type the parameters and return value instead',
  mutable: '`let` or `var` can be reassigned',
  grouped: 'it shares a statement with other declarations',
  nested: 'it is not directly in a module, function or block',
  selfName: 'the function expression refers to itself by another name',
  lexical: 'the arrow function uses the `this`, `arguments`, `super` or `new.target` around it',
  comment: 'a comment would be lost',
  throws: 'it only throws, so a declaration would return `void`, not `never`. Add `: never`',
}

const BLOCK_PARENTS = new Set([
  'Program',
  'BlockStatement',
  'StaticBlock',
  'TSModuleBlock',
  'ExportNamedDeclaration',
])

const FUNCTION_TYPES = new Set(['ArrowFunctionExpression', 'FunctionExpression'])

// A class's own `this` also stops at these, so an arrow outside them does not lend it.
const OWN_THIS = new Set(['FunctionExpression', 'FunctionDeclaration', 'PropertyDefinition', 'StaticBlock'])

function markArrows(node, borrowing) {
  for (let parent = node.parent; parent && !OWN_THIS.has(parent.type); parent = parent.parent) {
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

function refersToOwnName(sourceCode, { id, init }) {
  if (!init.id || init.id.name === id.name) return false
  return sourceCode.getDeclaredVariables(init).some(
    (variable) => variable.name === init.id.name && variable.references.length > 0,
  )
}

function blocker(sourceCode, declaration, declarator, borrowing) {
  const { id, init } = declarator
  const checks = {
    annotated: () => Boolean(id.typeAnnotation),
    mutable: () => declaration.kind !== 'const',
    grouped: () => declaration.declarations.length > 1,
    nested: () => !BLOCK_PARENTS.has(declaration.parent.type),
    selfName: () => refersToOwnName(sourceCode, declarator),
    lexical: () => borrowing.has(init),
    comment: () => losesComment(sourceCode, declaration, init),
    throws: () => !init.returnType && init.body.type === 'BlockStatement' && init.body.body.at(-1)?.type === 'ThrowStatement',
  }
  return Object.keys(checks).find((name) => checks[name]())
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

function isFunctionDeclarator({ init }) {
  return Boolean(init) && FUNCTION_TYPES.has(init.type)
}

const funcStyleRule = {
  meta: { fixable: 'code' },
  create(context) {
    const { sourceCode } = context
    const found = []
    // Arrows that read something from the scope around them that a function would redefine.
    const borrowing = new Set()
    function report(declaration) {
      const [declarator] = declaration.declarations.filter(isFunctionDeclarator)
      const reason = blocker(sourceCode, declaration, declarator, borrowing)
      const message = `\`${declarator.id.name}\` can be a function declaration.`
      context.report({
        node: declarator,
        message: reason ? `Convert \`${declarator.id.name}\` by hand: ${BLOCKERS[reason]}.` : message,
        fix: reason
          ? null
          : (fixer) => fixer.replaceText(declaration, declarationText(sourceCode, declarator)),
      })
    }
    return {
      ThisExpression: (node) => markArrows(node, borrowing),
      Super: (node) => markArrows(node, borrowing),
      MetaProperty: (node) => markArrows(node, borrowing),
      Identifier(node) {
        if (node.name === 'arguments') markArrows(node, borrowing)
      },
      VariableDeclaration(node) {
        if (node.declarations.some(isFunctionDeclarator)) found.push(node)
      },
      'Program:exit': () => found.forEach(report),
    }
  },
}

export default { meta: { name: 'codemod' }, rules: { 'func-style': funcStyleRule } }
