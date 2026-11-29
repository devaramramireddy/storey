import type { ReactNode } from "react";

/**
 * The Markdown subset for text widgets: # and ## headings, paragraphs, "- " lists,
 * **bold** and *italic*. Rendered as React elements only, so HTML stays inert text.
 */
function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const pattern = /\*\*([^*]+)\*\*|\*([^*]+)\*/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = pattern.exec(text))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    parts.push(
      match[1] ? <strong key={key++}>{match[1]}</strong> : <em key={key++}>{match[2]}</em>,
    );
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export function Markdown({ source }: { source: string }) {
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) {
      blocks.push(<p key={blocks.length}>{inline(paragraph.join(" "))}</p>);
      paragraph = [];
    }
    if (list.length) {
      blocks.push(
        <ul key={blocks.length} className="list-disc pl-5">
          {list.map((item, i) => (
            <li key={i}>{inline(item)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };
  for (const raw of source.slice(0, 10_000).split("\n")) {
    const line = raw.trimEnd();
    if (line.startsWith("## ")) {
      flush();
      blocks.push(
        <h4 key={blocks.length} className="font-semibold">
          {inline(line.slice(3))}
        </h4>,
      );
    } else if (line.startsWith("# ")) {
      flush();
      blocks.push(
        <h3 key={blocks.length} className="text-lg font-semibold">
          {inline(line.slice(2))}
        </h3>,
      );
    } else if (line.startsWith("- ")) {
      if (paragraph.length) flush();
      list.push(line.slice(2));
    } else if (!line.trim()) {
      flush();
    } else {
      if (list.length) flush();
      paragraph.push(line);
    }
  }
  flush();
  return <div className="flex flex-col gap-2 text-sm leading-relaxed">{blocks}</div>;
}
