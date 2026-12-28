type Model = { provider: string; api: string };

export function apertureToolsPayload(model: Model | undefined, payload: unknown): Record<string, unknown> | undefined {
  if (model?.provider !== "aperture-openai" || model.api !== "openai-responses") return;
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) return;
  const request = payload as Record<string, unknown>;
  if (!Array.isArray(request.tools)) return;
  return {
    ...request,
    tools: request.tools.map((tool: unknown) => {
      if (!tool || typeof tool !== "object" || Array.isArray(tool)) return tool;
      const value = tool as Record<string, unknown>;
      return value.type === "function" ? { ...value, strict: false } : value;
    }),
  };
}

function hasInvalidProperty(value: unknown): boolean {
  if (!value || typeof value !== "object") return false;
  if (Array.isArray(value)) return value.some(hasInvalidProperty);
  const schema = value as Record<string, unknown>;
  const properties = schema.properties;
  if (properties && typeof properties === "object" && !Array.isArray(properties) &&
      Object.keys(properties).some((key) => !/^[a-zA-Z0-9_.-]{1,64}$/.test(key))) return true;
  return Object.values(schema).some(hasInvalidProperty);
}

export function anthropicToolsPayload(model: Model | undefined, payload: unknown): Record<string, unknown> | undefined {
  if (model?.provider !== "aperture-anthropic" || model.api !== "anthropic-messages") return;
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) return;
  const request = payload as Record<string, unknown>;
  if (!Array.isArray(request.tools)) return;
  const tools = request.tools.filter((tool: unknown) => {
    if (!tool || typeof tool !== "object" || Array.isArray(tool)) return true;
    return !hasInvalidProperty((tool as Record<string, unknown>).input_schema);
  });
  if (tools.length !== request.tools.length) return { ...request, tools };
}

type Hook = (event: { payload: unknown }, ctx: { model?: Model }) => Record<string, unknown> | undefined;

export default function apertureToolCompat(pi: { on: (event: "before_provider_request", handler: Hook) => void }) {
  pi.on("before_provider_request", (event, ctx) =>
    apertureToolsPayload(ctx.model, event.payload) ?? anthropicToolsPayload(ctx.model, event.payload));
}
