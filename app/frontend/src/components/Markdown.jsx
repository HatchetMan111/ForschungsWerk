import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";

const components = {
  a({ node, ...props }) {
    return <a {...props} target="_blank" rel="noreferrer noopener" />;
  },
  table({ node, ...props }) {
    return (
      <div className="table-wrap">
        <table {...props} />
      </div>
    );
  },
  img({ node, ...props }) {
    return <img {...props} loading="lazy" alt={props.alt || ""} />;
  },
};

export default function Markdown({ children, className = "" }) {
  return (
    <div className={`markdown ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex, [rehypeHighlight, { ignoreMissing: true, detect: false }]]}
        components={components}
      >
        {children || ""}
      </ReactMarkdown>
    </div>
  );
}
