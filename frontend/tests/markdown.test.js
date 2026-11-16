import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  tokenizeCodeLine,
  parseInlineTokens,
  parseMarkdownBlocks,
} from '../src/components/chat/markdownParser.js';

test('tokenizeCodeLine colors Python code and comments accurately', () => {
  const line = 'def compute_hash(data: str) -> bool:  # Computes SHA';
  const tokens = tokenizeCodeLine(line, 'python');

  const types = tokens.map(t => t.type);
  assert.ok(types.includes('keyword'), 'should detect keyword "def"');
  assert.ok(types.includes('comment'), 'should detect comment "# Computes SHA"');

  const commentTok = tokens.find(t => t.type === 'comment');
  assert.equal(commentTok.text.trim(), '# Computes SHA');
});

test('tokenizeCodeLine colors SQL keywords and numbers', () => {
  const line = 'SELECT id, title FROM sessions WHERE count > 10;';
  const tokens = tokenizeCodeLine(line, 'sql');

  const keywords = tokens.filter(t => t.type === 'keyword').map(t => t.text);
  assert.ok(keywords.includes('SELECT'));
  assert.ok(keywords.includes('FROM'));
  assert.ok(keywords.includes('WHERE'));

  const numbers = tokens.filter(t => t.type === 'number').map(t => t.text);
  assert.ok(numbers.includes('10'));
});

test('parseInlineTokens handles bold, italic, inline code, and markdown links', () => {
  const text = 'Directive **V7** confirmed with `curl 127.0.0.1` and *fast* route via [Docs](https://narad.local)';
  const tokens = parseInlineTokens(text);

  const boldTok = tokens.find(t => t.type === 'bold');
  assert.ok(boldTok);
  assert.equal(boldTok.text, 'V7');

  const codeTok = tokens.find(t => t.type === 'code');
  assert.ok(codeTok);
  assert.equal(codeTok.text, 'curl 127.0.0.1');

  const italicTok = tokens.find(t => t.type === 'italic');
  assert.ok(italicTok);
  assert.equal(italicTok.text, 'fast');

  const linkTok = tokens.find(t => t.type === 'link');
  assert.ok(linkTok);
  assert.equal(linkTok.label, 'Docs');
  assert.equal(linkTok.url, 'https://narad.local');
});

test('parseMarkdownBlocks extracts code fences, tables, headers, and bullet items', () => {
  const md = [
    '## System Status',
    '',
    'Execution summary below:',
    '| Tool | Status | Latency |',
    '| --- | --- | --- |',
    '| bash | OK | 12ms |',
    '| smriti | OK | 4ms |',
    '',
    '```python',
    'import os',
    'print(os.uname())',
    '```',
    '',
    '> Live HUD active',
    '- Verified zero regression',
    '1. First item'
  ].join('\n');

  const blocks = parseMarkdownBlocks(md);
  const types = blocks.map(b => b.type);

  assert.ok(types.includes('h2'));
  assert.ok(types.includes('table'));
  assert.ok(types.includes('code'));
  assert.ok(types.includes('blockquote'));
  assert.ok(types.includes('bullet'));
  assert.ok(types.includes('numbered'));

  const codeBlock = blocks.find(b => b.type === 'code');
  assert.equal(codeBlock.language, 'python');
  assert.ok(codeBlock.code.includes('import os'));

  const tableBlock = blocks.find(b => b.type === 'table');
  assert.equal(tableBlock.rows.length, 3); // header + 2 rows
  assert.deepEqual(tableBlock.rows[0], ['Tool', 'Status', 'Latency']);
});
