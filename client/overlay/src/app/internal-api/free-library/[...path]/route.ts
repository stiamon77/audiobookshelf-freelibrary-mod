import { rejectCrossOriginRequest } from '@/lib/sameOriginRequest'
import { attachRefreshedSessionCookies, fetchBackendWithCookieRefresh } from '@/lib/serverBackendProxy'
import { cookies } from 'next/headers'
import { NextRequest, NextResponse } from 'next/server'

const MODULE_URL = process.env.FREE_LIBRARY_URL || 'http://127.0.0.1:13379'

/**
 * Proxy to the Free Library module, which listens on 127.0.0.1 only.
 * The visitor's own token goes along; the module lets administrators through and nobody else.
 */
async function forward(request: NextRequest, path: string[], init?: RequestInit): Promise<NextResponse> {
  const url = `${MODULE_URL}/${path.map(encodeURIComponent).join('/')}${request.nextUrl.search}`
  try {
    const result = await fetchBackendWithCookieRefresh(url, await cookies(), init)
    if (!result.ok) {
      const error = result.status === 401 || result.status === 403 ? 'forbidden' : 'internal'
      return attachRefreshedSessionCookies(NextResponse.json({ ok: false, error, params: {} }, { status: result.status }), result.refreshedTokens)
    }
    return attachRefreshedSessionCookies(NextResponse.json(await result.upstream.json()), result.refreshedTokens)
  } catch (error) {
    console.error('[FreeLibrary] module is not answering:', error instanceof Error ? error.message : error)
    return NextResponse.json({ ok: false, error: 'module_down', params: {} }, { status: 502 })
  }
}

export async function GET(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  return forward(request, (await params).path)
}

export async function POST(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params
  const isUpload = path[0] === 'upload'
  const rejected = rejectCrossOriginRequest(request, { requireJson: !isUpload })
  if (rejected) return rejected
  const headers = { 'Content-Type': isUpload ? 'application/octet-stream' : 'application/json' }
  return forward(request, path, { method: 'POST', headers, body: isUpload ? request.body : await request.text() })
}
