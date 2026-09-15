import { Client, type ThreadState } from "@langchain/langgraph-sdk";
import type {
  LangChainMessage,
  LangGraphMessagesEvent,
  LangGraphSendMessageConfig,
} from "@assistant-ui/react-langgraph";
import { classifyLatestHumanTurn } from "./workflow";

export type ChatApiContext = {
  apiUrl: string;
  assistantId: string;
  apiKey?: string | null;
  /** Deployment this UI talks to; stamped on runs as `metadata.environment`. */
  environment?: string;
  /** Authenticated representative; stamped on runs as `metadata.user_id`. */
  repId?: string | null;
};

const createClient = (ctx: Pick<ChatApiContext, "apiUrl" | "apiKey">) =>
  new Client({
    apiUrl: ctx.apiUrl,
    // The SDK turns `apiKey` into an `x-api-key` header on every request.
    // Pass `null` (not undefined) to suppress the env-var fallback that
    // would otherwise kick in if process.env happened to be polyfilled.
    apiKey: ctx.apiKey ?? null,
  });

export const createThread = (ctx: ChatApiContext) =>
  createClient(ctx).threads.create();

/**
 * Ask the server which deployment it is (`CONCIERGE_ENV`) so runs started from
 * this tab can be told apart from staging and from synthetic load. Falls back
 * to "production" when the route is unavailable.
 */
export const fetchEnvironment = async (
  ctx: Pick<ChatApiContext, "apiUrl" | "apiKey">,
): Promise<string> => {
  try {
    const res = await fetch(new URL("/concierge-api/session", ctx.apiUrl), {
      headers: ctx.apiKey ? { "X-Api-Key": ctx.apiKey } : {},
    });
    if (!res.ok) return "production";
    const body = (await res.json()) as { environment?: unknown };
    return typeof body.environment === "string" ? body.environment : "production";
  } catch {
    return "production";
  }
};

export const getThreadState = (
  ctx: ChatApiContext,
  threadId: string,
): Promise<ThreadState<Record<string, unknown>>> =>
  createClient(ctx).threads.getState(threadId);

const matchesParentMessages = (
  stateMessages: LangChainMessage[] | undefined,
  parentMessages: LangChainMessage[],
) => {
  if (!stateMessages || stateMessages.length !== parentMessages.length) return false;
  const hasStableIds =
    parentMessages.every((m) => typeof m.id === "string") &&
    stateMessages.every((m) => typeof m.id === "string");
  if (!hasStableIds) return false;
  return parentMessages.every((m, i) => m.id === stateMessages[i]?.id);
};

export const getCheckpointId = async (
  ctx: ChatApiContext,
  threadId: string,
  parentMessages: LangChainMessage[],
): Promise<string | null> => {
  const history = await createClient(ctx).threads.getHistory(threadId);
  for (const state of history) {
    const stateMessages = (state.values as { messages?: LangChainMessage[] })
      .messages;
    if (matchesParentMessages(stateMessages, parentMessages)) {
      return state.checkpoint.checkpoint_id ?? null;
    }
  }
  return null;
};

export type FeedbackScore = 0 | 1;

/**
 * Record a thumbs up/down against the LangSmith run that produced an
 * assistant message. The browser only ever sends the `run_id` and score —
 * the backend route (`/concierge-api/feedback`) calls the LangSmith SDK
 * server-side so `LANGSMITH_API_KEY` is never exposed to the client.
 *
 * The same `X-Api-Key` used for the agent server gates this custom route on
 * deployed hosts, so we forward it just like the SDK does.
 */
export const submitFeedback = async (
  ctx: ChatApiContext,
  params: { runId: string; score: FeedbackScore; comment?: string },
): Promise<void> => {
  const res = await fetch(new URL("/concierge-api/feedback", ctx.apiUrl), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(ctx.apiKey ? { "X-Api-Key": ctx.apiKey } : {}),
    },
    body: JSON.stringify({
      run_id: params.runId,
      score: params.score,
      comment: params.comment,
    }),
  });
  if (!res.ok) {
    throw new Error(`Feedback request failed (${res.status})`);
  }
};

export const sendMessage = (
  ctx: ChatApiContext,
  params: {
    threadId: string;
    messages: LangChainMessage[];
    config?: LangGraphSendMessageConfig & { abortSignal?: AbortSignal };
  },
): AsyncGenerator<LangGraphMessagesEvent<LangChainMessage>> => {
  const { checkpointId, abortSignal, ...restConfig } = params.config ?? {};
  const workflow = classifyLatestHumanTurn(params.messages);
  return createClient(ctx).runs.stream(params.threadId, ctx.assistantId, {
    // Request-level tracing metadata. Indexed by LangSmith, so dashboards,
    // run rules and per-representative quality analysis can filter on it.
    metadata: {
      environment: ctx.environment ?? "production",
      ...(ctx.repId ? { user_id: ctx.repId } : {}),
      ...(workflow ? { workflow } : {}),
    },
    input: params.messages.length > 0 ? { messages: params.messages } : null,
    streamMode: ["messages-tuple", "values"],
    streamSubgraphs: true,
    onDisconnect: "cancel",
    // assistant-ui passes `abortSignal`; langgraph-sdk expects `signal`.
    ...(abortSignal && { signal: abortSignal }),
    ...(checkpointId && { checkpoint_id: checkpointId }),
    ...restConfig,
  }) as AsyncGenerator<LangGraphMessagesEvent<LangChainMessage>>;
};
