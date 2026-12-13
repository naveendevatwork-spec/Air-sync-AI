import React from 'react';
import { AlertTriangle, CheckCircle2, Info, Loader2, Sparkles } from 'lucide-react';

export interface ExecutionStepItem {
  key: string;
  kind: 'node' | 'tool';
  name: string;
  label: string;
  status: 'running' | 'completed' | 'warning' | 'error';
  detail?: string | null;
  durationMs?: number;
}

interface Props {
  isRunning: boolean;
  isStreamingTokens: boolean;
  preparingHeadline?: string;
  statusText: string;
  elapsedMs: number;
  hasWarning: boolean;
  hasError: boolean;
  stepCount: number;
  onOpenDetails: () => void;
}

export const LiveExecutionStatus: React.FC<Props> = ({
  isRunning,
  isStreamingTokens,
  preparingHeadline = 'Air sync AI is preparing your response...',
  statusText,
  elapsedMs,
  hasWarning,
  hasError,
  stepCount,
  onOpenDetails,
}) => {
  const secs = (elapsedMs / 1000).toFixed(1);

  return (
    <div
      className={`chat-status-bar ${isRunning ? 'is-running' : hasError ? 'is-error' : hasWarning ? 'is-warning' : 'is-done'}`}
      role="status"
      aria-live="polite"
    >
      <div className="chat-status-main">
        <span className="chat-status-icon" aria-hidden="true">
          {isRunning ? (
            isStreamingTokens ? (
              <Sparkles size={15} className="chat-pulse-icon" />
            ) : (
              <Loader2 size={15} className="assist-spin" />
            )
          ) : hasError ? (
            <AlertTriangle size={15} />
          ) : hasWarning ? (
            <AlertTriangle size={15} />
          ) : (
            <CheckCircle2 size={15} />
          )}
        </span>

        <div className="chat-status-copy">
          {isRunning ? (
            <>
              <span className="chat-status-lead">
                {isStreamingTokens
                  ? preparingHeadline
                  : 'Air sync AI is thinking...'}
              </span>
              {!isStreamingTokens && (
                <span key={statusText} className="chat-status-sub chat-status-fade">
                  {statusText}
                </span>
              )}
            </>
          ) : (
            <span className="chat-status-lead muted">
              {hasWarning
                ? `Completed with partial data${elapsedMs ? ` (${secs}s)` : ''}`
                : `Verified ${stepCount} step${stepCount === 1 ? '' : 's'}${elapsedMs ? ` in ${secs}s` : ''}`}
            </span>
          )}
        </div>
      </div>

      <div className="chat-status-right">
        {isRunning && elapsedMs > 0 && <span className="chat-elapsed-badge">{secs}s</span>}
        <button
          type="button"
          className="chat-info-btn"
          onClick={onOpenDetails}
          title="View execution details"
          aria-label="View detailed AI execution steps"
        >
          <Info size={15} />
        </button>
      </div>
    </div>
  );
};
