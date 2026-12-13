import React, { useEffect, useRef, useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { api } from '../../../services/api';
import type {
  AgentChatResponse,
  AgentPendingAction,
  AgentStreamEvent,
  BookingDetail,
  StructuredRecoveryPayload,
} from '../../../types';
import { ChatInput } from './ChatInput';
import { ChatMessage, type ChatMessageModel } from './ChatMessage';
import { ExecutionDetailsDrawer } from './ExecutionDetailsDrawer';
import type { ExecutionStepItem } from './LiveExecutionStatus';
import { RecoveryActionCard } from './RecoveryActionCard';

interface Props {
  booking: BookingDetail | null;
  bookings?: BookingDetail[];
  onSelectBooking?: (bookingId: string) => void;
  onActionExecuted: () => Promise<void>;
}

const SUGGESTIONS = [
  'My flight is delayed. Find the earliest alternative flight and prepare rebooking.',
  'What benefits and vouchers can I get if my flight is delayed?',
  'Check my baggage status and flight gate updates.',
  'Compare IndiGo and Air India cancellation policies.',
];

const INITIAL_MESSAGE: ChatMessageModel = {
  id: 'welcome',
  role: 'assistant',
  text: 'Hello. I am **Air sync AI Travel Assist**. Ask me about your flight status, delay compensation under your airline policy, baggage tracking, or rebooking onto the earliest alternative flight.',
};

const EMOJI_RE = /[\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F]/gu;

function stripEmojis(text: string): string {
  return text.replace(EMOJI_RE, '');
}

function sanitizePassengerWarning(raw: string): string {
  const low = raw.toLowerCase();
  if (
    low.includes('mongodb') ||
    low.includes('ssl') ||
    low.includes('tls') ||
    low.includes('replicaset') ||
    low.includes('circuit breaker') ||
    low.includes('traceback')
  ) {
    return 'Baggage tracking is temporarily unavailable.';
  }
  return stripEmojis(raw);
}

function sanitizeStructured(payload: StructuredRecoveryPayload): StructuredRecoveryPayload {
  return {
    ...payload,
    partial_warnings: (payload.partial_warnings || []).map(sanitizePassengerWarning),
  };
}

export const TravelAssistChat: React.FC<Props> = ({
  booking,
  onActionExecuted,
}) => {
  const [messages, setMessages] = useState<ChatMessageModel[]>([INITIAL_MESSAGE]);
  const [input, setInput] = useState('');
  const [threadId, setThreadId] = useState<string | undefined>(undefined);
  const [pendingAction, setPendingAction] = useState<AgentPendingAction | null>(null);
  const [busy, setBusy] = useState(false);
  const [liveSteps, setLiveSteps] = useState<ExecutionStepItem[]>([]);
  const [liveIntent, setLiveIntent] = useState<string | null>(null);
  const [liveElapsedMs, setLiveElapsedMs] = useState(0);
  const [activeAssistantId, setActiveAssistantId] = useState<string | null>(null);
  const [detailsMsgId, setDetailsMsgId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const shouldStickToBottomRef = useRef(true);

  const handleScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    shouldStickToBottomRef.current = distanceFromBottom < 80;
  };

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el || !shouldStickToBottomRef.current) return;
    el.scrollTo({ top: el.scrollHeight, behavior: busy ? 'auto' : 'smooth' });
  }, [messages, liveSteps, pendingAction, busy]);

  useEffect(() => {
    if (!busy) return;
    const t0 = performance.now();
    const timer = window.setInterval(() => {
      setLiveElapsedMs(Math.round(performance.now() - t0));
    }, 100);
    return () => window.clearInterval(timer);
  }, [busy]);

  const upsertStep = (
    prev: ExecutionStepItem[],
    incoming: ExecutionStepItem,
  ): ExecutionStepItem[] => {
    const idx = prev.findIndex((s) => s.key === incoming.key);
    if (idx === -1) return [...prev, incoming];
    const next = [...prev];
    next[idx] = { ...next[idx], ...incoming };
    return next;
  };

  const applyFinalResponse = (
    assistantMsgId: string,
    resp: AgentChatResponse,
    finalSteps: ExecutionStepItem[],
    finalElapsedMs: number,
  ) => {
    setThreadId(resp.thread_id);
    setPendingAction(resp.requires_confirmation ? resp.pending_action || null : null);
    setMessages((prev) =>
      prev.map((m) =>
        m.id === assistantMsgId
          ? {
              ...m,
              text: stripEmojis(resp.reply),
              isStreaming: false,
              steps: finalSteps,
              elapsedMs: resp.elapsed_ms ?? finalElapsedMs,
              structured: resp.structured_response
                ? sanitizeStructured(resp.structured_response)
                : m.structured ?? null,
              meta: {
                mode: resp.mode,
                provider: resp.provider,
                model: resp.model,
                intent: resp.intent,
                intents: resp.intents,
                knowledgeScope: resp.knowledge_scope,
                airlineName: resp.active_airline_name,
                airlineCode: resp.active_airline_code,
                flightNumber: resp.flight_number,
                flightStatus: resp.flight_status,
                policyVerified: resp.policy_verified,
                policySources: resp.policy_sources,
              },
            }
          : m,
      ),
    );
  };

  const runStreamingRequest = async (
    textToSend: string,
    mode: 'chat' | 'confirm',
    confirmPayload?: { approved: boolean },
  ) => {
    setError(null);
    setPendingAction(null);
    setBusy(true);
    setLiveSteps([]);
    setLiveIntent(null);
    setLiveElapsedMs(0);
    shouldStickToBottomRef.current = true;

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;
    setActiveAssistantId(assistantMsgId);

    const controller = new AbortController();
    abortRef.current = controller;

    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', text: textToSend },
      { id: assistantMsgId, role: 'assistant', text: '', isStreaming: true },
    ]);

    let collectedSteps: ExecutionStepItem[] = [];
    let latestElapsed = 0;
    let completedHandled = false;
    let bufferedStructured: StructuredRecoveryPayload | null = null;
    let bufferedPendingAction: AgentPendingAction | null = null;

    const handleEvent = (ev: AgentStreamEvent) => {
      const d = ev.data || {};
      if (typeof d.elapsed_ms === 'number') {
        latestElapsed = d.elapsed_ms;
      }

      switch (ev.event) {
        case 'intent_detected':
          setLiveIntent(String(d.intent || ''));
          break;
        case 'node_started': {
          const item: ExecutionStepItem = {
            key: `node:${d.node}`,
            kind: 'node',
            name: String(d.node || ''),
            label: String(d.label || d.node),
            status: 'running',
          };
          collectedSteps = upsertStep(collectedSteps, item);
          setLiveSteps(collectedSteps);
          break;
        }
        case 'node_completed': {
          const item: ExecutionStepItem = {
            key: `node:${d.node}`,
            kind: 'node',
            name: String(d.node || ''),
            label: String(d.label || d.node),
            status: d.status === 'warning' ? 'warning' : 'completed',
            detail: d.detail ? sanitizePassengerWarning(String(d.detail)) : null,
            durationMs: typeof d.duration_ms === 'number' ? d.duration_ms : undefined,
          };
          collectedSteps = upsertStep(collectedSteps, item);
          setLiveSteps(collectedSteps);
          break;
        }
        case 'tool_started': {
          const item: ExecutionStepItem = {
            key: `tool:${d.tool}`,
            kind: 'tool',
            name: String(d.tool || ''),
            label: String(d.label || d.tool),
            status: 'running',
          };
          collectedSteps = upsertStep(collectedSteps, item);
          setLiveSteps(collectedSteps);
          break;
        }
        case 'tool_completed': {
          const item: ExecutionStepItem = {
            key: `tool:${d.tool}`,
            kind: 'tool',
            name: String(d.tool || ''),
            label: String(d.label || d.tool),
            status: d.status === 'warning' ? 'warning' : 'completed',
            detail: d.detail ? sanitizePassengerWarning(String(d.detail)) : null,
            durationMs: typeof d.duration_ms === 'number' ? d.duration_ms : undefined,
          };
          collectedSteps = upsertStep(collectedSteps, item);
          setLiveSteps(collectedSteps);
          break;
        }
        case 'recovery_recommendation': {
          // Hold structured cards until assistant text generation completes
          bufferedStructured = sanitizeStructured(d as unknown as StructuredRecoveryPayload);
          break;
        }
        case 'approval_required': {
          if (d.pending_action) {
            bufferedPendingAction = d.pending_action as AgentPendingAction;
          }
          break;
        }
        case 'assistant_token': {
          const delta = stripEmojis(String(d.delta || ''));
          if (delta) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId ? { ...m, text: m.text + delta, isStreaming: true } : m,
              ),
            );
          }
          break;
        }
        case 'assistant_message_completed': {
          completedHandled = true;
          const resp = d.response as AgentChatResponse;
          applyFinalResponse(assistantMsgId, resp, collectedSteps, latestElapsed);
          break;
        }
        case 'request_error': {
          completedHandled = true;
          setError(String(d.message || 'Unable to complete your request. Please try again.'));
          setMessages((prev) =>
            prev.filter((m) => m.id !== assistantMsgId || m.text.trim().length > 0),
          );
          break;
        }
        default:
          break;
      }
    };

    try {
      if (mode === 'confirm' && threadId && confirmPayload) {
        await api.agentConfirmStream(
          { thread_id: threadId, approved: confirmPayload.approved, booking_id: booking?.id },
          handleEvent,
          controller.signal,
        );
        if (confirmPayload.approved) {
          await onActionExecuted();
        }
      } else {
        await api.agentChatStream(
          { message: textToSend, booking_id: booking?.id, thread_id: threadId },
          handleEvent,
          controller.signal,
        );
      }

      if (!completedHandled) {
        if (bufferedPendingAction) {
          setPendingAction(bufferedPendingAction);
        }
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  isStreaming: false,
                  steps: collectedSteps,
                  elapsedMs: latestElapsed,
                  structured: bufferedStructured ?? m.structured ?? null,
                }
              : m,
          ),
        );
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                  ...m,
                  text: m.text
                    ? `${m.text}\n\n_(Response stopped by passenger.)_`
                    : 'Request cancelled.',
                  isStreaming: false,
                  steps: collectedSteps,
                  elapsedMs: latestElapsed,
                }
              : m,
          ),
        );
      } else {
        setError(
          err instanceof Error ? err.message : 'Unable to reach Travel Assist right now.',
        );
        setMessages((prev) =>
          prev.filter((m) => m.id !== assistantMsgId || m.text.trim().length > 0),
        );
      }
    } finally {
      abortRef.current = null;
      setBusy(false);
      setActiveAssistantId(null);
    }
  };

  const handleSend = (overrideText?: string) => {
    const trimmed = (overrideText ?? input).trim();
    if (!trimmed || busy) return;
    if (!overrideText) setInput('');
    void runStreamingRequest(trimmed, 'chat');
  };

  const handleConfirm = (approved: boolean) => {
    if (!threadId || !pendingAction || busy) return;
    void runStreamingRequest(
      approved ? `Confirm: ${pendingAction.summary}` : 'Decline pending action',
      'confirm',
      { approved },
    );
  };

  const handleReset = () => {
    if (busy) return;
    setMessages([INITIAL_MESSAGE]);
    setThreadId(undefined);
    setPendingAction(null);
    setLiveSteps([]);
    setError(null);
    setDetailsMsgId(null);
  };

  const handleSelectAlternative = (flightNumber: string) => {
    if (busy) return;
    handleSend(
      `Check seat availability and prepare rebooking onto flight ${flightNumber} for my current booking.`,
    );
  };

  const drawerTargetMsg = detailsMsgId
    ? messages.find((m) => m.id === detailsMsgId) || null
    : null;
  const drawerIsActive = Boolean(busy && detailsMsgId && detailsMsgId === activeAssistantId);
  const drawerSteps = drawerIsActive ? liveSteps : drawerTargetMsg?.steps || [];
  const drawerElapsed = drawerIsActive ? liveElapsedMs : drawerTargetMsg?.elapsedMs || 0;

  return (
    <div className="chat-workspace">
      <div className="chat-header">
        <div className="chat-header-left">
          <div className="assist-hero-header-copy">
            <div className="assist-hero-title-line">
              <h3 className="assist-hero-title">
                <span className="assist-brand-navy">Air sync AI</span>{' '}
                <span className="assist-brand-gradient">Travel Assistant</span>
              </h3>
              <span className="assist-sparkle-mark" aria-hidden="true">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
                  <defs>
                    <linearGradient id="airsyncSparkleGrad" x1="0" y1="0" x2="24" y2="24" gradientUnits="userSpaceOnUse">
                      <stop offset="0%" stopColor="#2563eb" />
                      <stop offset="100%" stopColor="#7c3aed" />
                    </linearGradient>
                  </defs>
                  <path
                    d="M11 2L13.1 7.9L19 10L13.1 12.1L11 18L8.9 12.1L3 10L8.9 7.9L11 2Z"
                    fill="url(#airsyncSparkleGrad)"
                  />
                  <path
                    d="M19 15L19.9 17.1L22 18L19.9 18.9L19 21L18.1 18.9L16 18L18.1 17.1L19 15Z"
                    fill="#7c3aed"
                  />
                </svg>
              </span>
              <span className="assist-live-pill">
                <span className="assist-live-dot" aria-hidden="true" />
                <span>Live AI</span>
              </span>
            </div>
            <p className="assist-hero-subtitle">
              Live flight recovery, policy assistance, and intelligent travel support.
            </p>
          </div>
        </div>

        <div className="chat-header-right">
          {messages.length > 1 && (
            <button
              type="button"
              className="chat-reset-btn"
              onClick={handleReset}
              disabled={busy}
              title="Start new conversation"
            >
              <RotateCcw size={14} />
              <span>New chat</span>
            </button>
          )}
        </div>
      </div>

      <div
        ref={scrollContainerRef}
        className="chat-scroll-area"
        onScroll={handleScroll}
      >
        <div className="chat-thread-inner">
          {messages.map((m) => {
            const isActiveTurn = Boolean(busy && m.id === activeAssistantId);
            const steps = isActiveTurn ? liveSteps : m.steps || [];
            const elapsed = isActiveTurn ? liveElapsedMs : m.elapsedMs || 0;

            return (
              <ChatMessage
                key={m.id}
                message={m}
                isActiveTurn={isActiveTurn}
                steps={steps}
                elapsedMs={elapsed}
                intentHint={isActiveTurn ? liveIntent : m.meta?.intent}
                onOpenDetails={() => setDetailsMsgId(m.id)}
                onSelectAlternative={handleSelectAlternative}
                disableActions={busy}
              />
            );
          })}

          {!busy && pendingAction && (
            <div className="chat-approval-slot">
              <RecoveryActionCard
                pendingAction={pendingAction}
                busy={busy}
                onApprove={() => handleConfirm(true)}
                onDecline={() => handleConfirm(false)}
              />
            </div>
          )}

          {messages.length <= 1 && (
            <div className="chat-starter-grid">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  type="button"
                  className="chat-starter-card"
                  disabled={busy}
                  onClick={() => handleSend(s)}
                >
                  <span>{s}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="chat-dock">
        <div className="chat-dock-inner">
          {error && <div className="assist-error-banner">{error}</div>}

          <ChatInput
            value={input}
            onChange={setInput}
            onSend={() => handleSend()}
            onStop={() => abortRef.current?.abort()}
            busy={busy}
          />
        </div>
      </div>

      <ExecutionDetailsDrawer
        open={Boolean(detailsMsgId)}
        onClose={() => setDetailsMsgId(null)}
        steps={drawerSteps}
        isRunning={drawerIsActive}
        elapsedMs={drawerElapsed}
        intent={drawerIsActive ? liveIntent : drawerTargetMsg?.meta?.intent}
        partialWarnings={drawerTargetMsg?.structured?.partial_warnings}
        modelLabel={
          drawerTargetMsg?.meta
            ? drawerTargetMsg.meta.mode === 'llm'
              ? drawerTargetMsg.meta.model
              : 'Grounded Backend Mode'
            : null
        }
      />
    </div>
  );
};
