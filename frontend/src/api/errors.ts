import type { ErrorResponsePayload, FieldError } from './types';

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: FieldError[];
  readonly requestId: string;

  constructor(params: {
    status: number;
    code: string;
    message: string;
    fieldErrors?: FieldError[];
    requestId?: string;
  }) {
    super(params.message);
    this.name = 'ApiError';
    this.status = params.status;
    this.code = params.code;
    this.fieldErrors = params.fieldErrors ?? [];
    this.requestId = params.requestId ?? 'unknown';
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/**
 * Map Pydantic `loc`-joined field names (e.g. "body.username" or "username")
 * to a flat field->message lookup for inline FormField rendering.
 */
export function extractFieldErrorMap(error: unknown): Record<string, string> {
  if (!isApiError(error)) {
    return {};
  }
  const result: Record<string, string> = {};
  for (const item of error.fieldErrors) {
    const cleanName = item.field.replace(/^body\./, '');
    if (cleanName && !result[cleanName]) {
      result[cleanName] = item.message;
    }
  }
  return result;
}

export function isErrorResponsePayload(value: unknown): value is ErrorResponsePayload {
  if (typeof value !== 'object' || value === null) {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.code === 'string' &&
    typeof candidate.message === 'string' &&
    Array.isArray(candidate.field_errors)
  );
}
