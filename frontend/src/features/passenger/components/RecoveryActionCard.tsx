import React from 'react';
import { CheckCircle, ShieldAlert, XCircle } from 'lucide-react';
import type { AgentPendingAction } from '../../../types';

interface Props {
  pendingAction: AgentPendingAction;
  busy?: boolean;
  onApprove: () => void;
  onDecline: () => void;
}

export const RecoveryActionCard: React.FC<Props> = ({
  pendingAction,
  busy = false,
  onApprove,
  onDecline,
}) => {
  return (
    <div className="assist-approval-bar" role="region" aria-label="Confirm Recovery Action">
      <div className="assist-approval-left">
        <span className="assist-approval-icon">
          <ShieldAlert size={18} />
        </span>
        <div>
          <div className="assist-approval-title">Confirmation Required Before Execution</div>
          <div className="assist-approval-summary">{pendingAction.summary}</div>
        </div>
      </div>

      <div className="assist-approval-actions">
        <button
          type="button"
          className="pax-btn-primary"
          disabled={busy}
          onClick={onApprove}
        >
          <CheckCircle size={15} /> Approve &amp; Execute
        </button>
        <button
          type="button"
          className="pax-btn-secondary"
          disabled={busy}
          onClick={onDecline}
        >
          <XCircle size={15} /> Decline
        </button>
      </div>
    </div>
  );
};
