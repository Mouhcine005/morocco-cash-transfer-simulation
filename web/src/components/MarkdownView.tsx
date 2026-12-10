import './markdown.css';

function inline(text: string) {
  return text.split(/(\{\{[^}]+\}\}|\*\*[^*]+\*\*|`[^`]+`)/g).map((part, index) => {
    if (part.startsWith('{{')) return <mark className="grounding-placeholder" key={index} title="Provenance disponible avec le rapport publié">{part}</mark>;
    if (part.startsWith('**')) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith('`')) return <code key={index}>{part.slice(1, -1)}</code>;
    return part;
  });
}

export default function MarkdownView({ source }: { source: string }) {
  const blocks = source.replaceAll('\r\n', '\n').split(/\n\s*\n/).filter(Boolean);
  return <div className="markdown-body">{blocks.map((block, index) => {
    const lines = block.split('\n');
    const heading = (lines[0] ?? '').match(/^(#{1,4})\s+(.+)$/);
    if (heading) {
      const level = (heading[1] ?? '').length;
      const content = inline(heading[2] ?? '');
      if (level === 1) return <h1 key={index}>{content}</h1>;
      if (level === 2) return <h2 key={index}>{content}</h2>;
      if (level === 3) return <h3 key={index}>{content}</h3>;
      return <h4 key={index}>{content}</h4>;
    }
    if (block.startsWith('>')) return <blockquote key={index}>{inline(block.replace(/^>\s?/gm, ''))}</blockquote>;
    if (lines.every(line => /^[-*]\s+/.test(line))) return <ul key={index}>{lines.map((line, lineIndex)=><li key={lineIndex}>{inline(line.replace(/^[-*]\s+/, ''))}</li>)}</ul>;
    if (lines.every(line => /^\d+[.)]\s+/.test(line))) return <ol key={index}>{lines.map((line, lineIndex)=><li key={lineIndex}>{inline(line.replace(/^\d+[.)]\s+/, ''))}</li>)}</ol>;
    if (block.startsWith('```')) return <pre key={index}><code>{block.replace(/^```[^\n]*\n?/, '').replace(/\n?```$/, '')}</code></pre>;
    if (/^---+$/.test(block.trim())) return <hr key={index}/>;
    return <p key={index}>{lines.map((line, lineIndex)=><span key={lineIndex}>{lineIndex>0&&<br/>}{inline(line)}</span>)}</p>;
  })}</div>;
}
