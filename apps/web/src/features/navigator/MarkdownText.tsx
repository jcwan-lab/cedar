import Markdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

const plugins = [remarkGfm];

// Only verified evidence cards can navigate or invoke actions. Never load remote media.
const elements = [
  "p", "br", "hr", "strong", "em", "del", "blockquote", "ul", "ol", "li",
  "h1", "h2", "h3", "h4", "h5", "h6", "pre", "code", "table", "thead", "tbody",
  "tr", "th", "td", "img", "input",
];
const components: Components = {
  img: ({ alt }) => <span>{alt}</span>,
  input: ({ checked }) => <input type="checkbox" checked={Boolean(checked)} disabled />,
  table: ({ children }) => (
    <div className="nav-table" tabIndex={0}>
      <table>{children}</table>
    </div>
  ),
  pre: ({ children }) => <pre tabIndex={0}>{children}</pre>,
};

export default function MarkdownText({ text }: { text: string }) {
  return (
    <Markdown
      remarkPlugins={plugins}
      components={components}
      allowedElements={elements}
      unwrapDisallowed
      skipHtml
    >
      {text}
    </Markdown>
  );
}
