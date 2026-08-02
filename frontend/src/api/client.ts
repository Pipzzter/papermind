/**
 * API Client
 *
 * Base HTTP client for API requests. Attaches the bearer token (read from
 * localStorage) to every request, including form uploads and blob fetches.
 * On a 401 response it clears the stored token and invokes the registered
 * unauthorized handler (wired up in main.ts to redirect to /login).
 */

const API_BASE_URL = import.meta.env.VITE_API_URL || '/api/v1'

/** localStorage key under which the access token is persisted. */
export const TOKEN_STORAGE_KEY = 'papermind_token'

/** A parsed Server-Sent Event: its `event:` name and JSON-decoded `data:`. */
export interface SseEvent {
  event: string
  data: unknown
}

interface RequestOptions {
  headers?: Record<string, string>
}

/**
 * Error thrown by the client. Carries the HTTP status so callers can branch
 * on it (e.g. show a friendly "no AI key" message on 403, or surface the
 * server's "no key for that provider" text on 422).
 */
export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string): void {
  try {
    localStorage.setItem(TOKEN_STORAGE_KEY, token)
  } catch {
    /* ignore storage failures (private mode, etc.) */
  }
}

export function clearToken(): void {
  try {
    localStorage.removeItem(TOKEN_STORAGE_KEY)
  } catch {
    /* ignore */
  }
}

/**
 * Handler invoked when any request returns 401. Registered from main.ts so the
 * client stays decoupled from the router/store (avoids circular imports).
 */
type UnauthorizedHandler = () => void
let unauthorizedHandler: UnauthorizedHandler | null = null

export function setUnauthorizedHandler(handler: UnauthorizedHandler): void {
  unauthorizedHandler = handler
}

/** Default per-request timeout (ms). A hung backend shouldn't block the UI. */
const DEFAULT_TIMEOUT_MS = 30_000
/** Binary downloads (PDFs, page images) can be larger, so allow more time. */
const DOWNLOAD_TIMEOUT_MS = 60_000

/**
 * `fetch` wrapped with an AbortController timeout. Pass `timeoutMs = null` to
 * disable it (file uploads, which manage their own lifetime and can be slow).
 * A timeout throws an {@link ApiError} with a friendly message and status 0, so
 * it never trips the 401 handler. Genuine network errors propagate unchanged.
 *
 * NOTE: `streamSSE` deliberately does NOT use this — it drives `fetch` directly
 * with the caller's own AbortSignal for cancellable, long-lived streams.
 */
async function fetchWithTimeout(
  input: string,
  init: RequestInit,
  timeoutMs: number | null,
): Promise<Response> {
  if (timeoutMs === null) return fetch(input, init)
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    return await fetch(input, { ...init, signal: controller.signal })
  } catch (err) {
    if (controller.signal.aborted) {
      throw new ApiError(
        'The request timed out — the server took too long to respond. Please try again.',
        0,
      )
    }
    throw err
  } finally {
    clearTimeout(timer)
  }
}

class ApiClient {
  private baseUrl: string

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl
  }

  /** Build headers, injecting the Authorization bearer token if present. */
  private authHeaders(extra?: Record<string, string>): Record<string, string> {
    const headers: Record<string, string> = { ...extra }
    const token = getToken()
    if (token) {
      headers['Authorization'] = `Bearer ${token}`
    }
    return headers
  }

  /** Centralised 401 handling: clear token + notify the app once. */
  private handleUnauthorized(): void {
    clearToken()
    if (unauthorizedHandler) unauthorizedHandler()
  }

  /** Parse an error body ({detail} convention) and throw an ApiError. */
  private async throwError(response: Response, fallback: string): Promise<never> {
    if (response.status === 401) {
      this.handleUnauthorized()
    }
    let detail = fallback
    try {
      const body = await response.json()
      if (body && typeof body.detail === 'string') detail = body.detail
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail || `HTTP ${response.status}`, response.status)
  }

  private async request<T>(
    method: string,
    path: string,
    body?: unknown,
    options?: RequestOptions,
  ): Promise<T> {
    const url = `${this.baseUrl}${path}`

    const headers = this.authHeaders({
      'Content-Type': 'application/json',
      ...options?.headers,
    })

    const response = await fetchWithTimeout(
      url,
      {
        method,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
      },
      DEFAULT_TIMEOUT_MS,
    )

    if (!response.ok) {
      await this.throwError(response, 'Request failed')
    }

    // 204 No Content (and other empty bodies) -> resolve as undefined.
    if (response.status === 204) {
      return undefined as T
    }
    const text = await response.text()
    return (text ? JSON.parse(text) : undefined) as T
  }

  async get<T>(path: string, options?: RequestOptions): Promise<T> {
    return this.request<T>('GET', path, undefined, options)
  }

  async post<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>('POST', path, body, options)
  }

  async put<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>('PUT', path, body, options)
  }

  async patch<T>(path: string, body?: unknown, options?: RequestOptions): Promise<T> {
    return this.request<T>('PATCH', path, body, options)
  }

  async delete<T>(path: string, options?: RequestOptions): Promise<T> {
    return this.request<T>('DELETE', path, undefined, options)
  }

  /**
   * POST an x-www-form-urlencoded body (used by the OAuth2 token endpoint,
   * which expects `username`/`password` fields rather than JSON).
   */
  async postUrlEncoded<T>(path: string, fields: Record<string, string>): Promise<T> {
    const url = `${this.baseUrl}${path}`
    const params = new URLSearchParams()
    for (const [key, value] of Object.entries(fields)) {
      params.append(key, value)
    }

    const response = await fetchWithTimeout(
      url,
      {
        method: 'POST',
        headers: this.authHeaders({
          'Content-Type': 'application/x-www-form-urlencoded',
        }),
        body: params.toString(),
      },
      DEFAULT_TIMEOUT_MS,
    )

    if (!response.ok) {
      await this.throwError(response, 'Request failed')
    }
    return response.json() as Promise<T>
  }

  /**
   * POST request with FormData (for file uploads). Sends the bearer token but
   * lets the browser set the multipart Content-Type/boundary automatically.
   */
  async postForm<T>(path: string, formData: FormData): Promise<T> {
    const url = `${this.baseUrl}${path}`

    // Uploads opt out of the timeout: a large file on a slow link can legitimately
    // take a while, and the server enforces its own size/time limits.
    const response = await fetchWithTimeout(
      url,
      {
        method: 'POST',
        headers: this.authHeaders(),
        body: formData,
      },
      null,
    )

    if (!response.ok) {
      await this.throwError(response, 'Upload failed')
    }
    return response.json() as Promise<T>
  }

  /**
   * Fetch a binary resource (PDF, page image) WITH the Authorization header and
   * return an object URL. The caller is responsible for revoking it via
   * URL.revokeObjectURL when no longer needed. Used because <img>/<iframe>
   * cannot send auth headers on their own.
   */
  async getObjectUrl(path: string): Promise<string> {
    const url = `${this.baseUrl}${path}`
    const response = await fetchWithTimeout(
      url,
      {
        method: 'GET',
        headers: this.authHeaders(),
      },
      DOWNLOAD_TIMEOUT_MS,
    )
    if (!response.ok) {
      await this.throwError(response, 'Failed to load file')
    }
    const blob = await response.blob()
    return URL.createObjectURL(blob)
  }

  /**
   * Fetch a resource WITH the Authorization header and return its decoded text.
   * Used by the document viewer to render markdown/plain-text documents (which
   * cannot be loaded via a plain element that can't send the auth header).
   */
  async getText(path: string): Promise<string> {
    const url = `${this.baseUrl}${path}`
    const response = await fetchWithTimeout(
      url,
      {
        method: 'GET',
        headers: this.authHeaders(),
      },
      DOWNLOAD_TIMEOUT_MS,
    )
    if (!response.ok) {
      await this.throwError(response, 'Failed to load file')
    }
    return response.text()
  }
}

export const api = new ApiClient(API_BASE_URL)

/**
 * POST `body` and stream a Server-Sent Events response as an async generator of
 * parsed {@link SseEvent}s.
 *
 * The shared `ApiClient` buffers whole JSON responses and cannot stream, so this
 * standalone helper drives `fetch` + a `ReadableStream` reader directly. It:
 * - attaches the bearer token (and clears it + notifies on 401, like the client),
 * - throws an {@link ApiError} for a non-OK response BEFORE yielding anything, so
 *   pre-stream failures (403 no key, 404 not-owned, 422 bad page) surface exactly
 *   like ordinary requests (the server does not open the stream in those cases),
 * - accepts an `AbortSignal` so callers can cancel an in-flight generation.
 *
 * Frames are `event: <name>\n` + one-or-more `data: <chunk>` lines, terminated by
 * a blank line; `data` is JSON-parsed (falling back to the raw string).
 */
export async function* streamSSE(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): AsyncGenerator<SseEvent> {
  const token = getToken()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'text/event-stream',
  }
  if (token) headers['Authorization'] = `Bearer ${token}`

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
    signal,
  })

  if (!response.ok) {
    if (response.status === 401) {
      clearToken()
      if (unauthorizedHandler) unauthorizedHandler()
    }
    let detail = `HTTP ${response.status}`
    try {
      const errBody = await response.json()
      if (errBody && typeof errBody.detail === 'string') detail = errBody.detail
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail, response.status)
  }

  if (!response.body) {
    throw new ApiError('Streaming is not supported in this environment', 0)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      // SSE frames are separated by a blank line. Process each complete frame.
      let sep: number
      while ((sep = buffer.indexOf('\n\n')) !== -1) {
        const rawFrame = buffer.slice(0, sep)
        buffer = buffer.slice(sep + 2)
        const parsed = parseSseFrame(rawFrame)
        if (parsed) yield parsed
      }
    }
    // Flush any trailing frame that wasn't blank-line terminated.
    const tail = parseSseFrame(buffer)
    if (tail) yield tail
  } finally {
    // Ensure the network stream is released if the consumer stops early / aborts.
    reader.cancel().catch(() => {})
  }
}

/** Parse one raw SSE frame (its lines) into an {@link SseEvent}, or null. */
function parseSseFrame(rawFrame: string): SseEvent | null {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of rawFrame.split('\n')) {
    if (line.startsWith('event:')) {
      event = line.slice(6).trim()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).replace(/^ /, ''))
    }
    // Lines starting with ':' are comments; blank lines are ignored.
  }
  if (dataLines.length === 0) return null
  const raw = dataLines.join('\n')
  let data: unknown = raw
  try {
    data = JSON.parse(raw)
  } catch {
    /* keep the raw string if it isn't JSON */
  }
  return { event, data }
}
