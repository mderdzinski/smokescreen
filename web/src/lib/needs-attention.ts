import type { OptOutRecord } from "./api";

export type AttentionViewState = "loading" | "error" | "empty" | "review";

type AttentionRecord = Pick<
  OptOutRecord,
  | "broker_name"
  | "missing_fields"
  | "needs_manual_reason"
  | "notes"
  | "requested_fields"
  | "requested_other_details"
  | "status"
  | "thread_id"
>;

export interface AttentionGuidance {
  title: string;
  recommendedStep: string;
}

export interface VerificationProfileGap {
  askedFor: string;
  missing: string;
  otherDetails: string;
}

const verificationFieldLabels: Record<string, string> = {
  home_address: "Home address",
  phone_number: "Phone number",
  email_alias: "Email alias",
  date_of_birth: "Date of birth",
  last_four_ssn: "Last four SSN",
  employer_name: "Employer name",
  documents: "Documents",
  other: "Other",
};

export function getAttentionViewState({
  hasError,
  isLoading,
  recordCount,
}: {
  hasError: boolean;
  isLoading: boolean;
  recordCount: number;
}): AttentionViewState {
  if (hasError) {
    return "error";
  }
  if (isLoading) {
    return "loading";
  }
  if (recordCount === 0) {
    return "empty";
  }
  return "review";
}

export function getAttentionGuidance(record: AttentionRecord): AttentionGuidance {
  if (record.needs_manual_reason?.reason_code === "broker_requires_web_form") {
    return {
      title: "Broker requires its web form",
      recommendedStep: "Submit the form yourself, then mark this item handled.",
    };
  }

  if (record.needs_manual_reason?.reason_code === "broker_rejected") {
    return {
      title: "Broker rejected the request",
      recommendedStep: "Review the reply, accept the rejection, or escalate with additional context.",
    };
  }

  if (record.status === "REJECTED") {
    return {
      title: "Broker rejected the request",
      recommendedStep: "Read the reply, change the request details, then retry — or mark handled.",
    };
  }

  if (record.status === "FAILED") {
    return {
      title: "Retry after checking details",
      recommendedStep: "Check the broker contact and reply. Retry when fixed, or mark handled.",
    };
  }

  return {
    title: "Review the broker reply",
    recommendedStep: "Open the source email. Resolve it yourself and mark handled, or retry the request.",
  };
}

export function getWebFormDetails(record: AttentionRecord) {
  const reason = record.needs_manual_reason;
  if (reason?.reason_code !== "broker_requires_web_form") {
    return null;
  }
  const { form_url, respond_by } = reason.classifier_output;
  const deadline = typeof respond_by === "string" ? respond_by : "";
  return {
    url: checkedFormUrl(form_url),
    deadline,
    overdue: Boolean(deadline) && deadline < new Date().toISOString().slice(0, 10),
  };
}

function checkedFormUrl(value: unknown): string | null {
  if (typeof value !== "string") return null;
  try {
    const { protocol } = new URL(value);
    return protocol === "http:" || protocol === "https:" ? value : null;
  } catch {
    return null;
  }
}

export function getBrokerReplyText(record: AttentionRecord): string {
  return (
    record.notes.trim() ||
    "No saved broker reply is available for this item. Open the source email if a thread is linked, then choose the safest next action."
  );
}

export function getNeedsManualSummary(record: AttentionRecord): string {
  return record.needs_manual_reason?.short_summary.trim() || getBrokerReplyText(record);
}

export function getVerificationProfileGap(record: AttentionRecord): VerificationProfileGap | null {
  const requestedFields = formatVerificationFields(record.requested_fields);
  const missingFields = formatVerificationFields(record.missing_fields);
  if (!requestedFields && !missingFields) {
    return null;
  }

  return {
    askedFor: requestedFields || "Unclear additional information",
    missing: missingFields || "Nothing",
    otherDetails: record.requested_other_details.trim(),
  };
}

export function getSourceEmailHref(threadId: string | null): string | null {
  const trimmedThreadId = threadId?.trim();
  if (!trimmedThreadId) {
    return null;
  }
  return `https://mail.google.com/mail/u/0/#all/${encodeURIComponent(trimmedThreadId)}`;
}

function formatVerificationFields(fields: string[]): string {
  return fields.map((field) => verificationFieldLabels[field] ?? field).join(", ");
}

export function getAttentionActionLabels({
  isMarkingHandled,
  isRetrying,
}: {
  isMarkingHandled: boolean;
  isRetrying: boolean;
}) {
  return {
    markHandled: isMarkingHandled ? "Marking handled" : "Mark handled",
    retry: isRetrying ? "Retrying" : "Retry",
    sourceEmail: "Source email",
  };
}
