import React, { useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Gift,
  Luggage,
  ShieldCheck,
} from 'lucide-react';
import type {
  AssistanceOptionCard,
  BaggageSummaryCard,
  PolicySourceCitation,
} from '../../../types';

interface Props {
  assistanceOptions: AssistanceOptionCard[];
  baggageSummary?: BaggageSummaryCard | null;
  policyCitations: PolicySourceCitation[];
  partialWarnings?: string[];
}

export const PolicySummaryCard: React.FC<Props> = ({
  assistanceOptions,
  baggageSummary,
  policyCitations,
  partialWarnings = [],
}) => {
  const [citationsOpen, setCitationsOpen] = useState(false);

  const hasAssist = assistanceOptions.length > 0;
  const hasBag = Boolean(baggageSummary);
  const hasCitations = policyCitations.length > 0;
  const hasWarnings = partialWarnings.length > 0;

  if (!hasAssist && !hasBag && !hasCitations && !hasWarnings) return null;

  return (
    <div className="assist-cards-stack">
      {hasWarnings && (
        <div className="assist-warning-banner">
          <AlertTriangle size={15} />
          <div>
            {partialWarnings.map((w, i) => (
              <div key={i}>{w}</div>
            ))}
          </div>
        </div>
      )}

      {hasAssist && (
        <div className="assist-section-box">
          <div className="assist-section-head">
            <Gift size={15} style={{ color: '#7c3aed' }} />
            <span>Assistance &amp; Policy Entitlements</span>
          </div>
          <div className="assist-assist-grid">
            {assistanceOptions.map((opt, idx) => (
              <div key={`${opt.voucher_type}-${idx}`} className="assist-assist-card">
                <div className="assist-assist-top">
                  <span className="assist-assist-title">{opt.title}</span>
                  <span className={`assist-elig-badge status-${opt.eligibility_status}`}>
                    {opt.eligibility_status === 'CONFIRMED' ? (
                      <>
                        <CheckCircle2 size={11} /> Confirmed
                      </>
                    ) : opt.eligibility_status === 'POLICY_RULE' ? (
                      <>
                        <BookOpen size={11} /> Policy Rule
                      </>
                    ) : (
                      opt.eligibility_status
                    )}
                  </span>
                </div>
                {typeof opt.amount_usd === 'number' && (
                  <div className="assist-assist-amt">Allowance: &#8377;{opt.amount_usd}</div>
                )}
                {opt.condition && <div className="assist-assist-cond">{opt.condition}</div>}
                {opt.source_citation && (
                  <div className="assist-assist-cite">
                    <ShieldCheck size={11} /> {opt.source_citation}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {hasBag && baggageSummary && (
        <div className="assist-bag-bar">
          <div className="assist-bag-left">
            <Luggage
              size={15}
              style={{ color: baggageSummary.available ? '#2563eb' : '#d97706' }}
            />
            <div>
              <strong>Tag {baggageSummary.baggage_tag || '—'}</strong>
              <span className="assist-dot">&bull;</span>
              <span>
                {baggageSummary.available
                  ? `${baggageSummary.status || 'TRACKED'} at ${baggageSummary.current_location || 'Airport'}`
                  : 'Baggage tracking is temporarily unavailable.'}
              </span>
            </div>
          </div>
        </div>
      )}

      {hasCitations && (
        <div className="assist-cite-box">
          <button
            type="button"
            className="assist-cite-toggle"
            onClick={() => setCitationsOpen((v) => !v)}
          >
            <span>
              <BookOpen size={13} /> Policy &amp; Regulatory Citations ({policyCitations.length})
            </span>
            {citationsOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
          {citationsOpen && (
            <div className="assist-cite-list">
              {policyCitations.map((src, i) => (
                <div key={`${src.document_id}-${i}`} className="assist-cite-item">
                  <strong>
                    [{src.scope === 'REGULATORY' ? 'DGCA' : src.airline_code || 'AIRLINE'} &bull;{' '}
                    {src.document_name} v{src.version}, p.{src.page_range}]
                  </strong>{' '}
                  {src.section_heading}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
