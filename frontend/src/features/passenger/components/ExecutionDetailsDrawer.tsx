import React, { useEffect } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  Sparkles,
  X,
  XCircle,
} from 'lucide-react';
import type { ExecutionStepItem } from './LiveExecutionStatus';

interface Props {
  open: boolean;
  onClose: () => void;
  steps: ExecutionStepItem[];
  isRunning: boolean;
  elapsedMs: number;
  intent?: string | null;
  partialWarnings?: string[];
  modelLabel?: string | null;
}

export const ExecutionDetailsDrawer: React.FC<Props> = ({
  open,
  onClose,
  steps,
  isRunning,
  elapsedMs,
  intent,
  partialWarnings = [],
  modelLabel,
}) => {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const completedCount = steps.filter((s) => s.status === 'completed').length;
  const warningCount = steps.filter((s) => s.status === 'warning').length;
  const secs = (elapsedMs / 1000).toFixed(2);

  return (
    <div
      className="exec-drawer-backdrop"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="AI Execution Verification Details"
    >
      <div className="exec-drawer-panel" onClick={(e) => e.stopPropagation()}>
        <div className="exec-drawer-handle" aria-hidden="true" />

        <div className="exec-drawer-header">
          <div>
            <div className="exec-drawer-title-row">
              <h4>Execution & Verification Log</h4>
              {intent && (
                <span className="exec-intent-chip">
                  <Sparkles size={11} /> {intent.replace(/_/g, ' ')}
                </span>
              )}
            </div>
            <p className="exec-drawer-sub">
              Real-time LangGraph pipeline &amp; backend service checks
            </p>
          </div>
          <button
            type="button"
            className="exec-close-btn"
            onClick={onClose}
            aria-label="Close execution details"
          >
            <X size={18} />
          </button>
        </div>

        <div className="exec-metrics-row">
          <div className="exec-metric-box">
            <span>Status</span>
            <strong>
              {isRunning
                ? 'Running...'
                : warningCount > 0
                  ? 'Partial Data'
                  : 'Verified'}
            </strong>
          </div>
          <div className="exec-metric-box">
            <span>Total Duration</span>
            <strong>
              <Clock size={12} /> {secs}s
            </strong>
          </div>
          <div className="exec-metric-box">
            <span>Operations</span>
            <strong>
              {completedCount}/{steps.length}
            </strong>
          </div>
        </div>

        {partialWarnings.length > 0 && (
          <div className="exec-warn-box">
            <AlertTriangle size={15} />
            <div>
              {partialWarnings.map((w, idx) => (
                <div key={idx}>{w}</div>
              ))}
            </div>
          </div>
        )}

        <div className="exec-steps-scroll">
          {steps.length === 0 ? (
            <div className="exec-empty">Waiting for LangGraph execution events...</div>
          ) : (
            steps.map((step) => (
              <div key={step.key} className={`exec-step-card status-${step.status}`}>
                <span className="exec-step-icon">
                  {step.status === 'running' ? (
                    <Loader2 size={15} className="assist-spin" style={{ color: '#2563eb' }} />
                  ) : step.status === 'warning' ? (
                    <AlertTriangle size={15} style={{ color: '#d97706' }} />
                  ) : step.status === 'error' ? (
                    <XCircle size={15} style={{ color: '#dc2626' }} />
                  ) : (
                    <CheckCircle2 size={15} style={{ color: '#059669' }} />
                  )}
                </span>

                <div className="exec-step-content">
                  <div className="exec-step-top">
                    <span className="exec-step-name">{step.label}</span>
                    <span className="exec-step-kind">{step.kind.toUpperCase()}</span>
                  </div>
                  {step.detail && <div className="exec-step-detail">{step.detail}</div>}
                </div>

                {typeof step.durationMs === 'number' && step.status !== 'running' && (
                  <span className="exec-step-dur">{step.durationMs}ms</span>
                )}
              </div>
            ))
          )}
        </div>

        {modelLabel && (
          <div className="exec-drawer-footer">
            <span>Model: {modelLabel}</span>
          </div>
        )}
      </div>
    </div>
  );
};
