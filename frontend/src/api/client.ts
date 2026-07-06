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

interface RequestOptions {
  headers?: Record<string, string>
}

/**
 * Error thrown by the client. Carries the HTTP status so callers can branch
 * on it (e.g. show a friendly "no Gemini key" message on 403).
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

    const response = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })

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

    const response = await fetch(url, {
      method: 'POST',
      headers: this.authHeaders({
        'Content-Type': 'application/x-www-form-urlencoded',
      }),
      body: params.toString(),
    })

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

    const response = await fetch(url, {
      method: 'POST',
      headers: this.authHeaders(),
      body: formData,
    })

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
    const response = await fetch(url, {
      method: 'GET',
      headers: this.authHeaders(),
    })
    if (!response.ok) {
      await this.throwError(response, 'Failed to load file')
    }
    const blob = await response.blob()
    return URL.createObjectURL(blob)
  }
}

export const api = new ApiClient(API_BASE_URL)
