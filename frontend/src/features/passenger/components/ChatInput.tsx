import React, { useEffect, useRef } from 'react';
import { ArrowUp, Loader2, Square } from 'lucide-react';

interface Props {
  value: string;
  onChange: (value: string) => void;
  onSend: () => void;
  onStop?: () => void;
  busy?: boolean;
  disabled?: boolean;
  placeholder?: string;
}

export const ChatInput: React.FC<Props> = ({
  value,
  onChange,
  onSend,
  onStop,
  busy = false,
  disabled = false,
  placeholder = 'Ask Air Sync AI about your flight, delays, baggage, or recovery options...',
}) => {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    const nextHeight = Math.min(Math.max(el.scrollHeight, 64), 180);
    el.style.height = `${nextHeight}px`;
    el.style.overflowY = el.scrollHeight > 180 ? 'auto' : 'hidden';
  }, [value]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (!busy && !disabled && value.trim()) {
        onSend();
      }
    }
  };

  const canSend = !busy && !disabled && value.trim().length > 0;

  return (
    <form
      className="chat-composer"
      onSubmit={(e) => {
        e.preventDefault();
        if (canSend) onSend();
      }}
    >
      <div className={`chat-input-box ${busy ? 'is-busy' : ''}`}>
        <textarea
          ref={textareaRef}
          className="chat-textarea"
          rows={2}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          disabled={disabled}
          aria-label="Message Air Sync AI Travel Assist"
        />

        <div className="chat-input-footer">
          <span className="chat-input-hint">
            <kbd>Enter</kbd> to send &middot; <kbd>Shift + Enter</kbd> for new line
          </span>

          <div className="chat-input-actions">
            {busy ? (
              <button
                type="button"
                className="chat-stop-pill"
                onClick={onStop}
                aria-label="Stop generating response"
              >
                <Square size={13} fill="currentColor" />
                <span>Stop</span>
              </button>
            ) : (
              <button
                type="submit"
                className={`chat-send-btn ${canSend ? 'ready' : ''}`}
                disabled={!canSend}
                aria-label="Send message"
              >
                {disabled ? (
                  <Loader2 size={18} className="assist-spin" />
                ) : (
                  <ArrowUp size={18} strokeWidth={2.5} />
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    </form>
  );
};
