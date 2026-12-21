"use client";
import { Fragment } from "react";

/** Minimal, safe Markdown renderer (no raw HTML) for assistant output: headings, lists,
 * tables, blockquotes, bold/italic and [S#] citation chips. */
function inline(text: string, onCite?: (id: string) => void): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|_[^_]+_|\[S\d+\])/g);
  return parts.map((p, i) => {
    if (/^\*\*[^*]+\*\*$/.test(p)) return <strong key={i}>{p.slice(2, -2)}</strong>;
    if (/^_[^_]+_$/.test(p)) return <em key={i} className="text-muted">{p.slice(1, -1)}</em>;
    const m = /^\[(S\d+)\]$/.exec(p);
    if (m) return <button key={i} className="cite" onClick={() => onCite?.(m[1])} title={`Source ${m[1]}`}>[{m[1]}]</button>;
    return <Fragment key={i}>{p}</Fragment>;
  });
}

export function Markdown({ text, onCite }: { text: string; onCite?: (id: string) => void }) {
  const lines = text.split("\n");
  const out: React.ReactNode[] = [];
  let i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (l.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) {
        if (!/^\|[\s:-]+\|/.test(lines[i]) || /[a-zA-Z0-9]/.test(lines[i])) rows.push(lines[i].split("|").slice(1, -1).map((c) => c.trim()));
        i++;
      }
      const [head, ...body] = rows;
      out.push(<div key={`t${i}`} className="overflow-x-auto"><table><thead><tr>{head.map((c, j) => <th key={j}>{inline(c, onCite)}</th>)}</tr></thead><tbody>{body.map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}>{inline(c, onCite)}</td>)}</tr>)}</tbody></table></div>);
      continue;
    }
    if (/^\s*[-*] /.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*] /.test(lines[i])) { items.push(lines[i].replace(/^\s*[-*] /, "")); i++; }
      out.push(<ul key={`u${i}`}>{items.map((it, k) => <li key={k}>{inline(it, onCite)}</li>)}</ul>);
      continue;
    }
    if (/^\d+\. /.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\. /.test(lines[i])) { items.push(lines[i].replace(/^\d+\. /, "")); i++; }
      out.push(<ol key={`o${i}`} className="list-decimal pl-5">{items.map((it, k) => <li key={k}>{inline(it, onCite)}</li>)}</ol>);
      continue;
    }
    if (l.startsWith("> ")) { out.push(<blockquote key={i}>{inline(l.slice(2), onCite)}</blockquote>); i++; continue; }
    if (l.startsWith("#### ") || l.startsWith("### ")) { out.push(<h3 key={i}>{inline(l.replace(/^#+ /, ""), onCite)}</h3>); i++; continue; }
    if (l.startsWith("## ") || l.startsWith("# ")) { out.push(<h2 key={i}>{inline(l.replace(/^#+ /, ""), onCite)}</h2>); i++; continue; }
    if (l.trim() === "" || l.trim() === "---") { i++; continue; }
    out.push(<p key={i}>{inline(l, onCite)}</p>);
    i++;
  }
  return <div className="md text-sm">{out}</div>;
}
