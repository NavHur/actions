// Cognitive Complexity per the SonarSource whitepaper (G. Ann Campbell, v1.7), matching pbp-complexity
// except that recursion is detected by binding, not by name (README.md).
// measure_complexity.py uses this rule when the repository has no cognitive-complexity rule.

import { functionName, isRecursiveCall } from './function-identity.mjs';

const DEFAULT_MAX = 15;

const STRUCTURAL_VISITORS = [
  'ConditionalExpression',
  'SwitchStatement',
  'ForStatement',
  'ForInStatement',
  'ForOfStatement',
  'WhileStatement',
  'DoWhileStatement',
  'CatchClause',
];

function isElseIf(node) {
  return (
    node.type === 'IfStatement' &&
    node.parent !== null &&
    node.parent !== undefined &&
    node.parent.type === 'IfStatement' &&
    node.parent.alternate === node
  );
}

// Counts runs of like operators in a flattened chain; `??` is shorthand and free.
function logicalOperatorRuns(root, seen) {
  let runs = 0;
  let previous = null;
  function walk(node) {
    if (node.type !== 'LogicalExpression' || node.operator === '??') return;
    seen.add(node);
    walk(node.left);
    if (node.operator !== previous) {
      runs += 1;
      previous = node.operator;
    }
    walk(node.right);
  }
  walk(root);
  return runs;
}

class ComplexityTraversal {
  stack = [];
  seenLogical = new WeakSet();
  nestingRegions = new WeakSet();
  regionFrames = new WeakMap();

  constructor(context) {
    this.context = context;
    const options = context.options[0];
    this.max = options && options.max !== undefined ? options.max : DEFAULT_MAX;
  }

  current() {
    return this.stack.length > 0 ? this.stack[this.stack.length - 1] : null;
  }

  fundamental(amount) {
    const frame = this.current();
    if (frame) frame.score += amount;
  }

  structural = (node) => {
    const frame = this.current();
    if (!frame) return;
    frame.score += 1 + frame.nesting;
    this.markNestingRegions(node);
  };

  markNestingRegions(node) {
    if (node.type === 'ConditionalExpression') {
      this.nestingRegions.add(node.consequent);
      this.nestingRegions.add(node.alternate);
    } else if (node.type === 'SwitchStatement') {
      for (const branch of node.cases) this.nestingRegions.add(branch);
    } else if (node.body) {
      this.nestingRegions.add(node.body);
    }
  }

  enterRegion = (node) => {
    const frame = this.current();
    if (!frame || !this.nestingRegions.has(node)) return;
    frame.nesting += 1;
    this.regionFrames.set(node, frame);
  };

  exitRegion = (node) => {
    const frame = this.regionFrames.get(node);
    if (frame) frame.nesting -= 1;
  };

  enterFunction = (node) => {
    const parent = this.current();
    this.stack.push({
      node,
      score: 0,
      recursionCounted: false,
      nesting: parent ? parent.nesting + 1 : 0,
    });
  };

  exitFunction = (node) => {
    const frame = this.stack.pop();
    const parent = this.current();
    if (parent) {
      parent.score += frame.score;
      return;
    }
    if (frame.score <= this.max) return;
    this.context.report({
      node,
      messageId: 'tooComplex',
      data: {
        name: functionName(node),
        score: String(frame.score),
        max: String(this.max),
      },
    });
  };

  enterIf = (node) => {
    if (isElseIf(node)) {
      this.fundamental(1);
    } else {
      this.structural(node);
    }
    this.nestingRegions.add(node.consequent);
    if (node.alternate && node.alternate.type !== 'IfStatement') {
      this.fundamental(1);
      this.nestingRegions.add(node.alternate);
    }
  };

  enterLogical = (node) => {
    if (node.operator === '??' || this.seenLogical.has(node)) return;
    this.fundamental(logicalOperatorRuns(node, this.seenLogical));
  };

  enterLabeledJump = (node) => {
    if (node.label) this.fundamental(1);
  };

  enterCall = (node) => {
    const frame = this.current();
    if (!frame || frame.recursionCounted) return;
    if (isRecursiveCall(this.context.sourceCode, node, frame.node)) {
      frame.recursionCounted = true;
      this.fundamental(1);
    }
  };

  visitors() {
    const visitors = {
      '*': this.enterRegion,
      '*:exit': this.exitRegion,
      ':function': this.enterFunction,
      ':function:exit': this.exitFunction,
      IfStatement: this.enterIf,
      LogicalExpression: this.enterLogical,
      BreakStatement: this.enterLabeledJump,
      ContinueStatement: this.enterLabeledJump,
      CallExpression: this.enterCall,
      NewExpression: this.enterCall,
    };
    for (const type of STRUCTURAL_VISITORS) {
      visitors[type] = this.structural;
    }
    return visitors;
  }
}

const cognitiveComplexityRule = {
  meta: {
    type: 'suggestion',
    docs: {
      description:
        'Limit the Cognitive Complexity of each top-level function, including its nested functions.',
    },
    schema: [
      {
        type: 'object',
        properties: { max: { type: 'integer', minimum: 0 } },
        additionalProperties: false,
      },
    ],
    messages: {
      tooComplex:
        'Function `{{name}}` has cognitive complexity {{score}}, above the limit of {{max}}. Split the branching into smaller named functions.',
    },
  },
  create(context) {
    return new ComplexityTraversal(context).visitors();
  },
};

export default {
  meta: { name: 'pbp' },
  rules: { 'cognitive-complexity': cognitiveComplexityRule },
};
