import React from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

interface Props {
  content: string;
  streaming?: boolean;
}

const safeUrlTransform = (uri: string): string => {
  const low = uri.trim().toLowerCase();
  if (low.startsWith('http://') || low.startsWith('https://') || low.startsWith('mailto:')) {
    return uri;
  }
  return '#';
};

export const AssistantMarkdown: React.FC<Props> = ({ content, streaming = false }) => {
  return (
    <div className={`assist-md ${streaming ? 'assist-md-streaming' : ''}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={safeUrlTransform}
        components={{
          table: ({ children }) => (
            <div className="assist-md-table-wrap">
              <table>{children}</table>
            </div>
          ),
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
      {streaming && <span className="assist-cursor" aria-hidden="true" />}
    </div>
  );
};
