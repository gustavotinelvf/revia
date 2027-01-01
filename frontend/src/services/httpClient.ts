import type {
  ApiStructuredErrorPayload,
  FastApiValidationErrorPayload,
  FastApiValidationIssue,
} from '../types/api'

const DEFAULT_TIMEOUT_MS = 15_000

export interface HttpRequestOptions {
  readonly method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  readonly body?: unknown
  readonly headers?: Readonly<Record<string, string>>
  readonly signal?: AbortSignal
  readonly timeoutMs?: number
}

export interface ApiClientErrorInit {
  readonly message: string
  readonly status: number | null
  readonly code: string
  readonly validationIssues?: readonly FastApiValidationIssue[]
  readonly responsePayload?: unknown
  readonly cause?: unknown
}

export class ApiClientError extends Error {
  readonly status: number | null
  readonly code: string
  readonly validationIssues: readonly FastApiValidationIssue[]
  readonly responsePayload: unknown

  constructor(init: ApiClientErrorInit) {
    super(init.message, { cause: init.cause })
    this.name = 'ApiClientError'
    this.status = init.status
    this.code = init.code
    this.validationIssues = init.validationIssues ?? []
    this.responsePayload = init.responsePayload
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isStructuredErrorPayload(
  value: unknown,
): value is ApiStructuredErrorPayload {
  return (
    isRecord(value) &&
    typeof value.error === 'string' &&
    typeof value.detail === 'string'
  )
}

function isValidationIssue(value: unknown): value is FastApiValidationIssue {
  return (
    isRecord(value) &&
    Array.isArray(value.loc) &&
    typeof value.msg === 'string' &&
    typeof value.type === 'string'
  )
}

function isFastApiValidationPayload(
  value: unknown,
): value is FastApiValidationErrorPayload {
  return (
    isRecord(value) &&
    Array.isArray(value.detail) &&
    value.detail.every(isValidationIssue)
  )
}

function normalizeBaseUrl(rawBaseUrl: string | undefined): string {
  if (!rawBaseUrl) {
    return ''
  }
  return rawBaseUrl.trim().replace(/\/+$/, '')
}

function buildUrl(baseUrl: string, path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  return `${baseUrl}${normalizedPath}`
}

async function parseResponseBody(response: Response): Promise<unknown> {
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('application/json')) {
    return response.json()
  }

  const text = await response.text()
  return text.length > 0 ? text : null
}

function createHttpError(status: number, payload: unknown): ApiClientError {
  if (isStructuredErrorPayload(payload)) {
    return new ApiClientError({
      message: payload.detail,
      status,
      code: payload.error,
      responsePayload: payload,
    })
  }

  if (isFastApiValidationPayload(payload)) {
    const firstIssue = payload.detail[0]
    const message = firstIssue
      ? `Request validation failed: ${firstIssue.msg}`
      : 'Request payload validation failed.'
    return new ApiClientError({
      message,
      status,
      code: 'request_validation_error',
      validationIssues: payload.detail,
      responsePayload: payload,
    })
  }

  if (isRecord(payload) && typeof payload.detail === 'string') {
    return new ApiClientError({
      message: payload.detail,
      status,
      code: `http_${status}`,
      responsePayload: payload,
    })
  }

  return new ApiClientError({
    message: `Backend request failed with HTTP ${status}.`,
    status,
    code: `http_${status}`,
    responsePayload: payload,
  })
}

export interface HttpClient {
  request<TResponse>(
    path: string,
    options?: HttpRequestOptions,
  ): Promise<TResponse>
  get<TResponse>(
    path: string,
    options?: Omit<HttpRequestOptions, 'method' | 'body'>,
  ): Promise<TResponse>
  post<TResponse>(
    path: string,
    body: unknown,
    options?: Omit<HttpRequestOptions, 'method' | 'body'>,
  ): Promise<TResponse>
}

export function createHttpClient(baseUrl?: string): HttpClient {
  const resolvedBaseUrl = normalizeBaseUrl(baseUrl)

  async function request<TResponse>(
    path: string,
    options: HttpRequestOptions = {},
  ): Promise<TResponse> {
    const {
      method = 'GET',
      body,
      headers = {},
      signal,
      timeoutMs = DEFAULT_TIMEOUT_MS,
    } = options

    const controller = new AbortController()
    let didTimeout = false

    const timeoutId = globalThis.setTimeout(() => {
      didTimeout = true
      controller.abort()
    }, timeoutMs)

    const onExternalAbort = (): void => {
      controller.abort()
    }

    if (signal) {
      if (signal.aborted) {
        globalThis.clearTimeout(timeoutId)
        throw new ApiClientError({
          message: 'Request was aborted before execution.',
          status: null,
          code: 'request_aborted',
        })
      }
      signal.addEventListener('abort', onExternalAbort, { once: true })
    }

    const requestHeaders: Record<string, string> = {
      Accept: 'application/json',
      ...headers,
    }

    let serializedBody: string | undefined
    if (body !== undefined) {
      requestHeaders['Content-Type'] = 'application/json'
      serializedBody = JSON.stringify(body)
    }

    try {
      const response = await fetch(buildUrl(resolvedBaseUrl, path), {
        method,
        headers: requestHeaders,
        body: serializedBody,
        signal: controller.signal,
      })

      const payload = await parseResponseBody(response)

      if (!response.ok) {
        throw createHttpError(response.status, payload)
      }

      return payload as TResponse
    } catch (error: unknown) {
      if (error instanceof ApiClientError) {
        throw error
      }

      if (error instanceof DOMException && error.name === 'AbortError') {
        throw new ApiClientError({
          message: didTimeout
            ? `Request timed out after ${timeoutMs} ms.`
            : 'Request was aborted.',
          status: null,
          code: didTimeout ? 'request_timeout' : 'request_aborted',
          cause: error,
        })
      }

      throw new ApiClientError({
        message:
          'Unable to reach the ReVia API server. Verify that the local backend is running.',
        status: null,
        code: 'network_error',
        cause: error,
      })
    } finally {
      globalThis.clearTimeout(timeoutId)
      if (signal) {
        signal.removeEventListener('abort', onExternalAbort)
      }
    }
  }

  return {
    request,
    get<TResponse>(
      path: string,
      options?: Omit<HttpRequestOptions, 'method' | 'body'>,
    ): Promise<TResponse> {
      return request<TResponse>(path, { ...options, method: 'GET' })
    },
    post<TResponse>(
      path: string,
      body: unknown,
      options?: Omit<HttpRequestOptions, 'method' | 'body'>,
    ): Promise<TResponse> {
      return request<TResponse>(path, { ...options, method: 'POST', body })
    },
  }
}

function readApiBaseUrl(): string | undefined {
  const meta = import.meta as ImportMeta & {
    readonly env?: { readonly VITE_API_BASE_URL?: string }
  }
  return meta.env?.VITE_API_BASE_URL
}

export const httpClient: HttpClient = createHttpClient(readApiBaseUrl())
