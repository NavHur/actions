// Prefer type aliases; an interface stays only where it must merge into another declaration.
// Merged from govstructure's prefer-type-alias and nearwork's type-definitions: either one's exemption exempts.

function isExternalModuleIndicator(node) {
  switch (node.type) {
    case 'ImportDeclaration':
    case 'ExportNamedDeclaration':
    case 'ExportDefaultDeclaration':
    case 'ExportAllDeclaration':
    case 'TSExportAssignment':
      return true;
    case 'TSImportEqualsDeclaration':
      return node.moduleReference.type === 'TSExternalModuleReference';
    default:
      return false;
  }
}

/** A `.d.ts` with no import or export declares globals, so its interfaces merge. */
function isAmbientScript(context) {
  return (
    context.filename.endsWith('.d.ts') &&
    !context.sourceCode.ast.body.some(isExternalModuleIndicator)
  );
}

/** `declare global { }`, `declare module 'name' { }` or a `declare namespace`. */
function isAmbientModule(node) {
  return (
    node.type === 'TSModuleDeclaration' &&
    (node.declare || node.kind === 'global' || node.id.type === 'Literal')
  );
}

/** Interfaces in these blocks extend existing declarations by merging; aliases cannot. */
function isMergedInterface(node) {
  for (let parent = node.parent; parent; parent = parent.parent) {
    if (isAmbientModule(parent)) return true;
  }
  return false;
}

const preferTypeAlias = {
  meta: {
    type: 'suggestion',
    docs: {
      description:
        'Prefer type aliases unless an interface must merge into a global, module or ambient namespace declaration.',
    },
    schema: [],
    messages: {
      preferAlias:
        'Use a type alias; only interfaces that merge (a global .d.ts, declare global, declare module, declare namespace) may stay.',
    },
  },
  create(context) {
    const ambientScript = isAmbientScript(context);
    return {
      TSInterfaceDeclaration(node) {
        if (ambientScript || isMergedInterface(node)) return;
        context.report({ node: node.id, messageId: 'preferAlias' });
      },
    };
  },
};

export default { meta: { name: 'types' }, rules: { 'prefer-type-alias': preferTypeAlias } };
