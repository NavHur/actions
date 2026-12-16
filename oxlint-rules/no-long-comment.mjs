// Caps the prose lines of a source comment; longer rationale belongs in documentation.
// JSDoc, trailing comments, blank lines, tooling directives and bare references are exempt.

const DEFAULT_MAX_LINES = 2;

// Pointer lines carry no prose, so they don't count toward the cap.
const REFERENCE = /^\s*(?:See|Ref|Refs?:)\s|https?:\/\/|^\s*[A-Z]{2,}-\d+\b/;

function escapeRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

// A line naming the documentation directory is a pointer too.
function referencePattern(docsPath) {
  if (docsPath === undefined) return REFERENCE;
  return new RegExp(`${REFERENCE.source}|${escapeRegExp(docsPath)}`);
}

function message(maxLines, docsPath) {
  const where = docsPath === undefined ? 'Move it to documentation' : `Extract it to ${docsPath}`;
  return (
    `Comment carries more than ${maxLines} ${maxLines === 1 ? 'line' : 'lines'} of rationale. ` +
    'Source comments should say what the code does; why it is this way belongs ' +
    `in documentation. ${where} and leave a one-line pointer.`
  );
}

// Tooling directives are machine-readable, not prose.
const DIRECTIVE =
  /^\s*(?:eslint-|oxlint-|@ts-|biome-ignore|prettier-ignore|v8 ignore|c8 ignore|istanbul |webpackChunkName|@vite-ignore)/;

function isDirective(text) {
  return DIRECTIVE.test(text);
}

/**
 * Counts the lines in a comment group that actually carry prose, ignoring
 * blank separator lines, tooling directives, and bare references.
 */
function proseLineCount(lines, reference) {
  return lines.filter((line) => {
    const text = line.replace(/^\s*(?:\/\/+|\/\*+|\*+\/?|\*)\s?/, '').trim();
    if (text === '') return false;
    if (isDirective(text)) return false;
    if (reference.test(text)) return false;
    return true;
  }).length;
}

const LINE_BREAK = /\r\n|[\r\n\u2028\u2029]/g;

function lineStartOffsets(text) {
  const starts = [0];
  for (const match of text.matchAll(LINE_BREAK)) starts.push(match.index + match[0].length);
  return starts;
}

class CommentGroups {
  groups = [];
  run = null;

  constructor(text) {
    this.text = text;
    this.lineStarts = lineStartOffsets(text);
  }

  lineOf(offset) {
    let lo = 0;
    let hi = this.lineStarts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (this.lineStarts[mid] <= offset) lo = mid;
      else hi = mid - 1;
    }
    return lo + 1;
  }

  startsLine(offset) {
    return (
      this.text
        .slice(this.lineStarts[this.lineOf(offset) - 1], offset)
        .trim() === ''
    );
  }

  add(comment) {
    const startLine = this.lineOf(comment.range[0]);
    if (comment.type === 'Block') {
      this.run = null;
      this.addBlock(comment, startLine);
      return;
    }
    if (!this.startsLine(comment.range[0])) {
      this.run = null;
      return;
    }
    this.addLine(comment.value, startLine);
  }

  addBlock(comment, startLine) {
    if (this.text.startsWith('/**', comment.range[0])) return;
    if (!this.startsLine(comment.range[0])) return;
    this.groups.push({
      lines: comment.value.split(LINE_BREAK),
      startLine,
      endLine: this.lineOf(comment.range[1]),
    });
  }

  addLine(value, startLine) {
    if (this.run && startLine === this.run.endLine + 1) {
      this.run.lines.push(value);
      this.run.endLine = startLine;
      return;
    }
    this.run = { lines: [value], startLine, endLine: startLine };
    this.groups.push(this.run);
  }
}

function checkFile(context, options) {
  const comments = context.sourceCode.getAllComments();
  if (!comments || comments.length === 0) return;
  const collector = new CommentGroups(context.sourceCode.getText());
  for (const comment of comments) collector.add(comment);
  const reference = referencePattern(options.docsPath);
  for (const group of collector.groups) {
    if (proseLineCount(group.lines, reference) <= options.maxLines) continue;
    context.report({
      message: message(options.maxLines, options.docsPath),
      loc: {
        start: { line: group.startLine, column: 0 },
        end: { line: group.endLine, column: 1 },
      },
    });
  }
}

const noLongComment = {
  meta: {
    type: 'suggestion',
    docs: { description: 'Cap the prose lines of a source comment.' },
    schema: [
      {
        type: 'object',
        properties: {
          maxLines: { type: 'integer', minimum: 0 },
          docsPath: { type: 'string', minLength: 1 },
        },
        additionalProperties: false,
      },
    ],
  },
  create(context) {
    const options = { maxLines: DEFAULT_MAX_LINES, ...context.options[0] };
    return {
      Program() {
        checkFile(context, options);
      },
    };
  },
};

export default { meta: { name: 'comments' }, rules: { 'no-long-comment': noLongComment } };
