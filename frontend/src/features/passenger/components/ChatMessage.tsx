import React from 'react';
import { Bot, ShieldAlert, ShieldCheck } from 'lucide-react';
import type { PolicySourceCitation, StructuredRecoveryPayload } from '../../../types';
import { AssistantMarkdown } from './AssistantMarkdown';
import { AssistantThinkingIndicator } from './AssistantThinkingIndicator';
import { FlightRecommendationCard } from './FlightRecommendationCard';
import { FlightStatusCard } from './FlightStatusCard';
import type { ExecutionStepItem } from './LiveExecutionStatus';
import { PolicySummaryCard } from './PolicySummaryCard';

export interface ChatMessageModel {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  isStreaming?: boolean;
  steps?: ExecutionStepItem[];
  elapsedMs?: number;
  structured?: StructuredRecoveryPayload | null;
  meta?: {
    mode: string;
    provider: string;
    model: string;
    intent?: string;
    intents?: string[];
    knowledgeScope?: string;
    airlineName?: string | null;
    airlineCode?: string | null;
    flightNumber?: string | null;
    flightStatus?: string | null;
    policyVerified?: boolean;
    policySources?: PolicySourceCitation[];
  };
}

interface Props {
  message: ChatMessageModel;
  isActiveTurn: boolean;
  steps: ExecutionStepItem[];
  elapsedMs: number;
  intentHint?: string | null;
  onOpenDetails: () => void;
  onSelectAlternative: (flightNumber: string) => void;
  disableActions?: boolean;
}

export const ChatMessage: React.FC<Props> = ({
  message,
  isActiveTurn,
  steps,
  elapsedMs,
  intentHint,
  onOpenDetails,
  onSelectAlternative,
  disableActions = false,
}) => {
  if (message.role === 'user') {
    return (
      <div className="chat-row user">
        <div className="chat-user-bubble">{message.text}</div>
      </div>
    );
  }

  const isStreamingTokens = Boolean(message.isStreaming && message.text.length > 0);
  const showThinkingBar = isActiveTurn || steps.length > 0;
  const structured = message.structured;
  const displayMode = structured?.display_mode || (structured ? 'recovery' : 'none');

  return (
    <div className="chat-row assistant">
      <div className="chat-assistant-avatar" aria-hidden="true">
        <Bot size={17} />
      </div>

      <div className="chat-assistant-column">
        {showThinkingBar && (
          <AssistantThinkingIndicator
            steps={steps}
            isRunning={isActiveTurn}
            isStreamingTokens={isStreamingTokens}
            elapsedMs={elapsedMs}
            intent={intentHint || message.meta?.intent}
            onOpenDetails={onOpenDetails}
          />
        )}

        {message.text && (
          <div className="chat-assistant-card">
            <AssistantMarkdown content={message.text} streaming={Boolean(message.isStreaming)} />
          </div>
        )}

        {!message.isStreaming && structured && displayMode !== 'none' && (
          <div className="chat-structured-cards">
            {(displayMode === 'flight_status' || displayMode === 'booking') && (
              <FlightStatusCard
                flightStatus={structured.flight_status}
                bookingContext={structured.booking_context}
              />
            )}

            {displayMode === 'recovery' && (
              <FlightRecommendationCard
                flightStatus={structured.flight_status}
                disruptionSummary={structured.disruption_summary}
                alternatives={structured.alternative_flights || []}
                onSelectAlternative={onSelectAlternative}
                disableActions={disableActions}
              />
            )}

            {(displayMode === 'recovery' || displayMode === 'policy' || displayMode === 'baggage') && (
              <PolicySummaryCard
                assistanceOptions={
                  displayMode === 'baggage' ? [] : structured.assistance_options || []
                }
                baggageSummary={
                  displayMode === 'policy' ? null : structured.baggage_summary
                }
                policyCitations={
                  displayMode === 'baggage' ? [] : structured.policy_citations || []
                }
                partialWarnings={structured.partial_warnings || []}
              />
            )}
          </div>
        )}

        {message.meta && (
          <div className="assist-msg-footer">
            <span className="assist-footer-pill">
              {message.meta.mode === 'llm' ? message.meta.model : 'Grounded Backend Mode'}
            </span>
            {message.meta.airlineName && (
              <span className="assist-footer-pill">
                {message.meta.airlineName}
                {message.meta.flightNumber ? ` • ${message.meta.flightNumber}` : ''}
              </span>
            )}
            {message.meta.knowledgeScope === 'AIRLINE_POLICY' && (
              <span
                className={`assist-footer-pill ${message.meta.policyVerified ? 'verified' : 'warn'}`}
              >
                {message.meta.policyVerified ? (
                  <>
                    <ShieldCheck size={11} /> Policy Verified
                  </>
                ) : (
                  <>
                    <ShieldAlert size={11} /> No Policy Match
                  </>
                )}
              </span>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
