/**
 * Lightweight, zero-dependency Markdown & Code Tokenizer for NARAD HUD Chat.
 * Parses markdown blocks (code fences, tables, headers, lists, blockquotes)
 * and tokenizes code snippets for syntax coloring.
 */

const KEYWORDS_SET = new Set([
  'def', 'class', 'return', 'import', 'from', 'as', 'if', 'elif', 'else',
  'for', 'while', 'try', 'except', 'finally', 'with', 'async', 'await',
  'const', 'let', 'var', 'function', 'new', 'throw', 'switch', 'case',
  'break', 'continue', 'SELECT', 'FROM', 'WHERE', 'INSERT', 'UPDATE',
  'DELETE', 'JOIN', 'LEFT', 'RIGHT', 'INNER', 'GROUP', 'BY', 'ORDER',
  'LIMIT', 'CREATE', 'TABLE', 'ALTER', 'DROP', 'PRAGMA'
]);

const BOOLEANS_SET = new Set([
  'true', 'false', 'null', 'undefined', 'True', 'False', 'None'
]);

/**
 * Tokenize a single line of code into syntax tokens.
 * @param {string} line
 * @param {string} lang
 * @returns {Array<{ type: 'plain'|'keyword'|'string'|'number'|'boolean'|'comment', text: string }>}
 */
export function tokenizeCodeLine(line, lang = '') {
  if (!line) return [{ type: 'plain', text: '' }];

  const cleanLang = (lang || '').toLowerCase();

  // 1. Detect comments
  let commentMatch = null;
  if (['python', 'bash', 'sh', 'yaml', 'yml'].includes(cleanLang)) {
    commentMatch = line.match(/^(.*?)(\s*#.*)$/);
  } else if (cleanLang === 'sql') {
    commentMatch = line.match(/^(.*?)(\s*--.*)$/);
  } else {
    commentMatch = line.match(/^(.*?)(\s*\/\/.*)$/);
  }

  let prefix = line;
  let commentText = null;
  if (commentMatch) {
    prefix = commentMatch[1];
    commentText = commentMatch[2];
  }

  // 2. Tokenize strings, numbers, words in non-comment prefix
  const tokenRegex = /(".*?"|'.*?'|`.*?`|\b[a-zA-Z_][a-zA-Z0-9_]*\b|\b\d+(?:\.\d+)?\b)/g;
  const tokens = [];
  let lastIdx = 0;
  let match;

  while ((match = tokenRegex.exec(prefix)) !== null) {
    if (match.index > lastIdx) {
      tokens.push({
        type: 'plain',
        text: prefix.slice(lastIdx, match.index),
      });
    }

    const matchText = match[0];
    if (matchText.startsWith('"') || matchText.startsWith("'") || matchText.startsWith('`')) {
      tokens.push({ type: 'string', text: matchText });
    } else if (BOOLEANS_SET.has(matchText)) {
      tokens.push({ type: 'boolean', text: matchText });
    } else if (/^\d+(?:\.\d+)?$/.test(matchText)) {
      tokens.push({ type: 'number', text: matchText });
    } else if (KEYWORDS_SET.has(matchText)) {
      tokens.push({ type: 'keyword', text: matchText });
    } else {
      tokens.push({ type: 'plain', text: matchText });
    }

    lastIdx = tokenRegex.lastIndex;
  }

  if (lastIdx < prefix.length) {
    tokens.push({ type: 'plain', text: prefix.slice(lastIdx) });
  }

  if (commentText) {
    tokens.push({ type: 'comment', text: commentText });
  }

  return tokens;
}

/**
 * Parses inline formatting (bold, italic, inline code, external links).
 * @param {string} text
 * @returns {Array<{ type: 'plain'|'bold'|'italic'|'code'|'link', text: string, label?: string, url?: string }>}
 */
export function parseInlineTokens(text) {
  if (!text) return [];

  const rawTokens = text.split(/(\*\*.*?\*\*|\*.*?\*|`.*?`|\[.*?\]\(.*?\))/g);
  const result = [];

  for (const tok of rawTokens) {
    if (!tok) continue;
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      result.push({ type: 'bold', text: tok.slice(2, -2) });
    } else if (tok.startsWith('*') && tok.endsWith('*') && tok.length > 2) {
      result.push({ type: 'italic', text: tok.slice(1, -1) });
    } else if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      result.push({ type: 'code', text: tok.slice(1, -1) });
    } else {
      const linkMatch = tok.match(/^\[(.*?)\]\((.*?)\)$/);
      if (linkMatch) {
        result.push({
          type: 'link',
          text: tok,
          label: linkMatch[1],
          url: linkMatch[2],
        });
      } else {
        result.push({ type: 'plain', text: tok });
      }
    }
  }

  return result;
}

/**
 * Parses markdown text into high-level structural blocks.
 * @param {string} content
 * @returns {Array<{ type: string, [key: string]: any }>}
 */
export function parseMarkdownBlocks(content = '') {
  if (!content) return [];

  const lines = content.split('\n');
  const parsedBlocks = [];
  let inCodeBlock = false;
  let codeLanguage = '';
  let codeBuffer = [];
  let inTable = false;
  let tableRows = [];

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    // 1. Fenced Code Block
    if (trimmed.startsWith('```')) {
      if (inCodeBlock) {
        parsedBlocks.push({
          type: 'code',
          language: codeLanguage,
          code: codeBuffer.join('\n'),
        });
        codeBuffer = [];
        codeLanguage = '';
        inCodeBlock = false;
      } else {
        if (inTable) {
          parsedBlocks.push({ type: 'table', rows: tableRows });
          tableRows = [];
          inTable = false;
        }
        inCodeBlock = true;
        codeLanguage = trimmed.slice(3).trim();
      }
      continue;
    }

    if (inCodeBlock) {
      codeBuffer.push(line);
      continue;
    }

    // 2. Table Row Detection (lines with pipe characters)
    if (trimmed.startsWith('|') && trimmed.endsWith('|') && trimmed.length > 2) {
      // Check if divider row (e.g. |---|---| or |:---:|)
      const isDivider = trimmed.split('').every(ch => ch === '|' || ch === '-' || ch === ':' || ch === ' ');
      if (!isDivider) {
        const cells = trimmed
          .slice(1, -1)
          .split('|')
          .map((c) => c.trim());
        tableRows.push(cells);
      }
      inTable = true;
      continue;
    } else if (inTable) {
      parsedBlocks.push({ type: 'table', rows: tableRows });
      tableRows = [];
      inTable = false;
    }

    // 3. Blank lines
    if (!trimmed) {
      parsedBlocks.push({ type: 'spacer' });
      continue;
    }

    // 4. Headers
    if (trimmed.startsWith('### ')) {
      parsedBlocks.push({ type: 'h3', text: trimmed.slice(4) });
      continue;
    }
    if (trimmed.startsWith('## ')) {
      parsedBlocks.push({ type: 'h2', text: trimmed.slice(3) });
      continue;
    }
    if (trimmed.startsWith('#### ')) {
      parsedBlocks.push({ type: 'h4', text: trimmed.slice(5) });
      continue;
    }

    // 5. Blockquotes
    if (trimmed.startsWith('> ')) {
      parsedBlocks.push({ type: 'blockquote', text: trimmed.slice(2) });
      continue;
    }

    // 6. Bullet lists
    if (trimmed.startsWith('- ') || trimmed.startsWith('* ') || trimmed.startsWith('• ')) {
      parsedBlocks.push({
        type: 'bullet',
        text: trimmed.slice(2),
      });
      continue;
    }

    // 7. Numbered lists
    const numberedMatch = trimmed.match(/^(\d+)\.\s+(.*)$/);
    if (numberedMatch) {
      parsedBlocks.push({
        type: 'numbered',
        num: numberedMatch[1],
        text: numberedMatch[2],
      });
      continue;
    }

    // 8. Standard paragraph
    parsedBlocks.push({ type: 'paragraph', text: line });
  }

  // Flush remaining buffers
  if (inCodeBlock && codeBuffer.length > 0) {
    parsedBlocks.push({
      type: 'code',
      language: codeLanguage,
      code: codeBuffer.join('\n'),
    });
  }
  if (inTable && tableRows.length > 0) {
    parsedBlocks.push({ type: 'table', rows: tableRows });
  }

  return parsedBlocks;
}
