import React, { useState, useMemo } from 'react';
import { Copy, Check, Terminal, ExternalLink } from 'lucide-react';
import {
  tokenizeCodeLine,
  parseInlineTokens,
  parseMarkdownBlocks,
} from './markdownParser';

/**
 * Renders highlighted code line by line with line numbers.
 */
function highlightCode(code, lang = '') {
  if (!code) return '';
  const lines = code.split('\n');

  return lines.map((line, lineIdx) => {
    const parts = tokenizeCodeLine(line, lang);

    return (
      <div key={lineIdx} className="table-row leading-relaxed font-mono">
        <span className="table-cell pr-3 select-none text-[11px] text-slate-600 text-right w-6">
          {lineIdx + 1}
        </span>
        <span className="table-cell">
          {parts.map((p, pIdx) => {
            if (p.type === 'keyword') {
              return (
                <span key={pIdx} className="text-cyan-300 font-semibold">
                  {p.text}
                </span>
              );
            }
            if (p.type === 'string') {
              return (
                <span key={pIdx} className="text-amber-300">
                  {p.text}
                </span>
              );
            }
            if (p.type === 'number') {
              return (
                <span key={pIdx} className="text-emerald-400">
                  {p.text}
                </span>
              );
            }
            if (p.type === 'boolean') {
              return (
                <span key={pIdx} className="text-rose-400 font-medium">
                  {p.text}
                </span>
              );
            }
            if (p.type === 'comment') {
              return (
                <span key={pIdx} className="text-slate-500 italic">
                  {p.text}
                </span>
              );
            }
            return (
              <span key={pIdx} className="text-slate-200">
                {p.text}
              </span>
            );
          })}
        </span>
      </div>
    );
  });
}

/**
 * Fenced code block with header, language tag, copy button, and syntax styling.
 */
function CodeBlock({ code, language }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const displayLang = (language || 'plaintext').toUpperCase();

  return (
    <div className="my-2.5 rounded-lg border border-narad-border/60 bg-[#060913] overflow-hidden shadow-hud-subtle font-mono text-xs">
      {/* Code Header Bar */}
      <div className="px-3 py-1.5 border-b border-narad-border/40 bg-narad-card/60 flex items-center justify-between select-none">
        <div className="flex items-center gap-1.5 text-narad-cyan text-[11px] font-semibold tracking-wider">
          <Terminal size={12} className="text-narad-cyan" />
          <span>{displayLang}</span>
        </div>
        <button
          type="button"
          onClick={handleCopy}
          className="flex items-center gap-1 text-[10px] text-narad-textDim hover:text-white px-2 py-0.5 rounded border border-narad-border/40 hover:bg-narad-card transition-colors cursor-pointer"
          title="Copy code to clipboard"
          aria-label="Copy code to clipboard"
        >
          {copied ? (
            <>
              <Check size={11} className="text-emerald-400" />
              <span className="text-emerald-400">COPIED</span>
            </>
          ) : (
            <>
              <Copy size={11} />
              <span>COPY</span>
            </>
          )}
        </button>
      </div>

      {/* Code Body */}
      <div className="p-3 overflow-x-auto text-[11.5px] font-mono leading-relaxed bg-[#050811]/90">
        <div className="table w-full">{highlightCode(code, language)}</div>
      </div>
    </div>
  );
}

/**
 * Markdown Table renderer with horizontal scroll protection.
 */
function MarkdownTable({ rows }) {
  if (!rows || rows.length === 0) return null;

  const headerRow = rows[0];
  const bodyRows = rows.slice(1);

  return (
    <div className="my-2.5 overflow-x-auto rounded-lg border border-narad-border/50 bg-[#070c18] text-xs">
      <table className="w-full text-left border-collapse">
        <thead>
          <tr className="border-b border-narad-border/50 bg-narad-card/60">
            {headerRow.map((cell, idx) => (
              <th
                key={idx}
                className="px-3 py-2 font-display text-[11px] font-semibold tracking-wider text-narad-cyan uppercase select-none"
              >
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-narad-border/20 font-mono text-[11.5px]">
          {bodyRows.map((row, rIdx) => (
            <tr
              key={rIdx}
              className="hover:bg-narad-card/40 transition-colors duration-150"
            >
              {row.map((cell, cIdx) => (
                <td key={cIdx} className="px-3 py-2 text-slate-300">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Helper to render inline formatting (bold, italic, code, links).
 */
function renderInlineFormatting(text) {
  if (!text) return null;
  const tokens = parseInlineTokens(text);

  return tokens.map((tok, idx) => {
    if (tok.type === 'bold') {
      return (
        <strong key={idx} className="text-cyan-100 font-semibold">
          {tok.text}
        </strong>
      );
    }
    if (tok.type === 'italic') {
      return (
        <em key={idx} className="text-slate-300 italic">
          {tok.text}
        </em>
      );
    }
    if (tok.type === 'code') {
      return (
        <code
          key={idx}
          className="bg-narad-card/80 px-1.5 py-0.5 rounded text-narad-cyan font-mono text-xs border border-narad-border/40"
        >
          {tok.text}
        </code>
      );
    }
    if (tok.type === 'link') {
      return (
        <a
          key={idx}
          href={tok.url}
          target="_blank"
          rel="noopener noreferrer"
          className="text-narad-cyan hover:underline inline-flex items-center gap-0.5 font-medium"
        >
          {tok.label}
          <ExternalLink size={10} className="inline opacity-70" />
        </a>
      );
    }
    return tok.text;
  });
}

/**
 * Full Markdown Content Renderer for NARAD HUD messages.
 * Handles headings, code blocks, lists, blockquotes, tables, and paragraphs.
 */
export default function MarkdownContent({ content = '', isStreaming = false }) {
  const blocks = useMemo(() => parseMarkdownBlocks(content), [content]);

  return (
    <div className="font-sans text-sm selection:bg-narad-cyan/30 selection:text-white space-y-1">
      {blocks.map((block, idx) => {
        if (block.type === 'code') {
          return (
            <CodeBlock
              key={idx}
              code={block.code}
              language={block.language}
            />
          );
        }
        if (block.type === 'table') {
          return <MarkdownTable key={idx} rows={block.rows} />;
        }
        if (block.type === 'h2') {
          return (
            <h3
              key={idx}
              className="text-narad-cyan font-display font-semibold text-sm tracking-wide mt-3 mb-1.5"
            >
              {renderInlineFormatting(block.text)}
            </h3>
          );
        }
        if (block.type === 'h3') {
          return (
            <h4
              key={idx}
              className="text-narad-cyan/90 font-display font-semibold text-xs tracking-wide mt-2.5 mb-1"
            >
              {renderInlineFormatting(block.text)}
            </h4>
          );
        }
        if (block.type === 'h4') {
          return (
            <h5
              key={idx}
              className="text-slate-200 font-display font-semibold text-xs tracking-wide mt-2 mb-1"
            >
              {renderInlineFormatting(block.text)}
            </h5>
          );
        }
        if (block.type === 'blockquote') {
          return (
            <blockquote
              key={idx}
              className="border-l-2 border-narad-cyan/50 pl-3 py-1 my-1.5 text-xs italic text-slate-300 bg-narad-card/20 rounded-r"
            >
              {renderInlineFormatting(block.text)}
            </blockquote>
          );
        }
        if (block.type === 'bullet') {
          return (
            <div
              key={idx}
              className="flex items-start gap-2 my-0.5 pl-1 leading-relaxed"
            >
              <span className="text-narad-saffron text-xs mt-0.5 flex-shrink-0 select-none">
                •
              </span>
              <span className="flex-1">{renderInlineFormatting(block.text)}</span>
            </div>
          );
        }
        if (block.type === 'numbered') {
          return (
            <div
              key={idx}
              className="flex items-start gap-2 my-0.5 pl-1 leading-relaxed font-sans"
            >
              <span className="text-narad-cyan font-mono text-xs mt-0.5 flex-shrink-0 select-none">
                {block.num}.
              </span>
              <span className="flex-1">{renderInlineFormatting(block.text)}</span>
            </div>
          );
        }
        if (block.type === 'spacer') {
          return <div key={idx} className="h-1.5" />;
        }
        return (
          <p key={idx} className="leading-relaxed">
            {renderInlineFormatting(block.text)}
          </p>
        );
      })}

      {/* Live terminal typing cursor during streaming */}
      {isStreaming && (
        <span
          className="inline-block w-2 h-3.5 bg-narad-cyan ml-1 animate-pulse align-middle shadow-[0_0_8px_#00f0ff]"
          aria-hidden="true"
        />
      )}
    </div>
  );
}
