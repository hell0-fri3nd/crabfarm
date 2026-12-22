import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

import type { Components, ExtraProps } from 'react-markdown';

type CustomMarkdownProps = {
  text: string;
};

const REMARK_PLUGINS = [remarkGfm];

// react-markdown passes its syntax-tree node to every component; it must not reach the DOM
const omitNode = <P extends ExtraProps>(props: P): Omit<P, 'node'> => {
  const rest = { ...props };
  delete rest.node;
  return rest;
};

const COMPONENTS = {
  h1: (props) => <h3 {...omitNode(props)} className="text-base font-semibold tracking-tight" />,
  h2: (props) => <h3 {...omitNode(props)} className="text-base font-semibold tracking-tight" />,
  h3: (props) => <h4 {...omitNode(props)} className="font-semibold" />,
  ul: (props) => (
    <ul {...omitNode(props)} className="flex list-disc flex-col gap-1.5 pl-5 marker:text-muted-foreground" />
  ),
  ol: (props) => (
    <ol {...omitNode(props)} className="flex list-decimal flex-col gap-1.5 pl-5 marker:text-muted-foreground" />
  ),
  li: (props) => <li {...omitNode(props)} className="pl-1 [&>ol]:mt-1.5 [&>ul]:mt-1.5" />,
  strong: (props) => <strong {...omitNode(props)} className="font-semibold text-foreground" />,
  a: (props) => (
    <a
      {...omitNode(props)}
      target="_blank"
      rel="noreferrer"
      className="text-primary underline underline-offset-4 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
    />
  ),
  blockquote: (props) => (
    <blockquote {...omitNode(props)} className="border-l-2 border-border pl-3 text-muted-foreground" />
  ),
  code: (props) => <code {...omitNode(props)} className="rounded bg-muted px-1 py-0.5 font-mono text-sm" />,
  pre: (props) => (
    <pre
      {...omitNode(props)}
      className="max-w-full overflow-x-auto rounded-lg bg-muted p-3 font-mono text-sm [&>code]:bg-transparent [&>code]:p-0"
    />
  ),
  hr: (props) => <hr {...omitNode(props)} className="border-border" />,
  // Wide tables scroll inside the answer, never the page; the region is focusable so keyboards can scroll it
  table: (props) => (
    <div
      role="region"
      aria-label="Table"
      tabIndex={0}
      className="max-w-full overflow-x-auto rounded-lg border border-border outline-none [scrollbar-width:thin] focus-visible:ring-3 focus-visible:ring-ring/50"
    >
      <table {...omitNode(props)} className="w-full border-collapse text-sm tabular-nums" />
    </div>
  ),
  thead: (props) => <thead {...omitNode(props)} className="bg-muted/60" />,
  tbody: (props) => <tbody {...omitNode(props)} className="[&>tr:last-child>td]:border-b-0" />,
  th: (props) => (
    <th {...omitNode(props)} className="border-b border-border px-3 py-2 text-left font-semibold whitespace-nowrap" />
  ),
  td: (props) => <td {...omitNode(props)} className="border-b border-border px-3 py-2 align-top" />,
} satisfies Components;

const CustomMarkdown = ({ text }: CustomMarkdownProps) => (
  <div className="flex min-w-0 flex-col gap-3">
    <Markdown remarkPlugins={REMARK_PLUGINS} components={COMPONENTS}>
      {text}
    </Markdown>
  </div>
);

export default CustomMarkdown;
