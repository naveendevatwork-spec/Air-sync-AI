import React from 'react';
import { LiveExecutionStatus, type ExecutionStepItem } from './LiveExecutionStatus';

const FRIENDLY_RUNNING_TEXT: Record<string, string> = {
  intent_detection: 'Understanding your request...',
  passenger_context_retrieval: 'Fetching passenger booking and PNR details...',
  get_passenger_booking: 'Fetching passenger booking and PNR details...',
  flight_status_retrieval: 'Checking live flight status...',
  get_flight_status: 'Checking live flight status...',
  disruption_assessment: 'Assessing flight disruption...',
  status_and_airport_parallel: 'Checking live flight status and terminal info...',
  baggage_and_status_parallel: 'Checking flight status and baggage tracking...',
  recovery_parallel_research: 'Searching flights and verifying airline policies...',
  search_alternative_flights: 'Searching available alternative flights...',
  search_near_flights: 'Checking live schedules via OAG...',
  get_oag_master_data: 'Checking airport and carrier reference data...',
  get_available_seats: 'Checking available seats...',
  seats_and_connection_analysis: 'Checking seats and assessing connection risks...',
  calculate_connection_risk: 'Assessing connecting flight risks...',
  check_voucher_eligibility: 'Evaluating meal, lounge, and hotel assistance...',
  get_baggage_status: 'Checking baggage tracking information...',
  search_airline_policies: 'Retrieving official airline policies...',
  llm_generation: 'Generating AI response...',
  get_airport_information: 'Checking terminal and transfer desk details...',
  recommendation_and_approval: 'Preparing your response...',
  status_and_booking: 'Checking live flight status...',
  baggage_only: 'Checking baggage tracking information...',
  policy_and_context_parallel: 'Retrieving official airline policy...',
  connection_risk_only: 'Assessing connecting flight risks...',
  action_execution_and_verify: 'Executing and verifying your booking update...',
  rebook_flight: 'Confirming seat and updating reservation...',
  issue_voucher: 'Issuing your recovery voucher...',
};

export function derivePreparingHeadline(intent?: string | null): string {
  switch (intent) {
    case 'FLIGHT_STATUS_QUERY':
    case 'PASSENGER_BOOKING_QUERY':
      return 'Air sync AI is preparing your flight update...';
    case 'BAGGAGE_STATUS_QUERY':
      return 'Air sync AI is preparing your baggage update...';
    case 'AIRLINE_POLICY_QUERY':
    case 'VOUCHER_AND_ASSISTANCE_QUERY':
      return 'Air sync AI is preparing your answer...';
    case 'DELAY_RECOVERY':
    case 'CANCELLATION_RECOVERY':
    case 'ALTERNATIVE_FLIGHT_SEARCH':
    case 'REBOOKING_REQUEST':
      return 'Air sync AI is preparing recovery recommendations...';
    default:
      return 'Air sync AI is preparing your response...';
  }
}

export function deriveLiveStatusLabel(
  steps: ExecutionStepItem[],
  isStreamingTokens: boolean,
  intent?: string | null,
): string {
  if (isStreamingTokens) {
    return derivePreparingHeadline(intent);
  }

  const runningTools = steps.filter((s) => s.status === 'running' && s.kind === 'tool');
  if (runningTools.length >= 2) {
    const names = new Set(runningTools.map((t) => t.name));
    if (names.has('search_alternative_flights') && names.has('search_airline_policies')) {
      return 'Searching flights and verifying airline policies...';
    }
    if (names.has('get_available_seats') && names.has('calculate_connection_risk')) {
      return 'Checking seat availability and connection risks...';
    }
    if (names.has('get_flight_status') && names.has('get_baggage_status')) {
      return 'Checking live flight status and baggage tracking...';
    }
    if (names.has('search_airline_policies') && names.has('check_voucher_eligibility')) {
      return 'Retrieving official airline policy and checking eligibility...';
    }
    const first = FRIENDLY_RUNNING_TEXT[runningTools[0].name] || `${runningTools[0].label}...`;
    return `${first.replace(/\.\.\.$/, '')} (+${runningTools.length - 1} parallel)...`;
  }

  if (runningTools.length === 1) {
    const tool = runningTools[0];
    return FRIENDLY_RUNNING_TEXT[tool.name] || `${tool.label}...`;
  }

  const runningNodes = steps.filter((s) => s.status === 'running' && s.kind === 'node');
  if (runningNodes.length > 0) {
    const latestNode = runningNodes[runningNodes.length - 1];
    return FRIENDLY_RUNNING_TEXT[latestNode.name] || `${latestNode.label}...`;
  }

  if (steps.length > 0) {
    const last = steps[steps.length - 1];
    if (last.name === 'recommendation_and_approval') {
      return derivePreparingHeadline(intent);
    }
    return 'Analyzing retrieved information...';
  }

  return 'Understanding your request...';
}

interface Props {
  steps: ExecutionStepItem[];
  isRunning: boolean;
  isStreamingTokens: boolean;
  elapsedMs: number;
  intent?: string | null;
  onOpenDetails: () => void;
}

export const AssistantThinkingIndicator: React.FC<Props> = ({
  steps,
  isRunning,
  isStreamingTokens,
  elapsedMs,
  intent,
  onOpenDetails,
}) => {
  if (!isRunning && steps.length === 0) return null;

  const statusText = deriveLiveStatusLabel(steps, isStreamingTokens, intent);
  const preparingHeadline = derivePreparingHeadline(intent);
  const hasWarning = steps.some((s) => s.status === 'warning');
  const hasError = steps.some((s) => s.status === 'error');

  return (
    <LiveExecutionStatus
      isRunning={isRunning}
      isStreamingTokens={isStreamingTokens}
      preparingHeadline={preparingHeadline}
      statusText={statusText}
      elapsedMs={elapsedMs}
      hasWarning={hasWarning}
      hasError={hasError}
      stepCount={steps.length}
      onOpenDetails={onOpenDetails}
    />
  );
};
