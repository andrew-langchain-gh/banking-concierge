/**
 * The bounded set of concierge workflows we stamp on runs as
 * `metadata.workflow`.
 *
 * A fixed vocabulary (rather than free text) is what makes per-workflow
 * error-rate / latency / cost breakdowns chartable in LangSmith. The
 * classifier is deliberately keyword-only and returns `undefined` when
 * nothing matches: an absent key is better for dashboards than a wrong one.
 */
export type Workflow =
  | "policy_question"
  | "account_lookup"
  | "transactions"
  | "identity_verification"
  | "money_movement"
  | "branch_locator"
  | "out_of_scope";

const RULES: ReadonlyArray<readonly [Workflow, RegExp]> = [
  [
    "money_movement",
    /\b(transfers?|move \$?\d+|wire|send (money|\$)|zelle|bill pay|payment)\b/i,
  ],
  [
    "identity_verification",
    /\b(verif(y|ication)|ssn|social security|date of birth|dob|last four|security question)\b/i,
  ],
  ["transactions", /\b(transactions?|recent (charges|activity)|deposits?)\b/i],
  ["branch_locator", /\b(branch|branches|atm|nearest|zip ?code)\b/i],
  [
    "account_lookup",
    /\b(cust-\d+|look ?up|account (info|information)|balances?|on file|profile)\b/i,
  ],
  [
    "policy_question",
    /\b(fees?|policy|limit|apy|apr|rate|dispute|enroll|waive|statements?|(debit|credit) card|checking|savings|how do i|how long|can i|what('| i)?s the)\b/i,
  ],
];

export const classifyWorkflow = (text: string): Workflow | undefined =>
  RULES.find(([, pattern]) => pattern.test(text))?.[0];

const textOf = (content: unknown): string => {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((part) =>
        typeof part === "object" && part !== null && "text" in part
          ? String((part as { text?: unknown }).text ?? "")
          : "",
      )
      .join(" ");
  }
  return "";
};

/** Classify the most recent human turn of a conversation. */
export const classifyLatestHumanTurn = (
  messages: ReadonlyArray<{ role?: string; content?: unknown }>,
): Workflow | undefined => {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const message = messages[i];
    if (message?.role !== "human" && message?.role !== "user") continue;
    return classifyWorkflow(textOf(message.content));
  }
  return undefined;
};
