const apiOrigin = process.env.FIELD_API_ORIGIN ?? 'http://127.0.0.1:8047'
const config = {
  output: 'standalone',
  env: {FIELD_API_ORIGIN: apiOrigin},
  poweredByHeader: false,
  experimental: {cpus:2, proxyTimeout:90000},
  async rewrites(){return [{source:'/v1/:path*',destination:apiOrigin+'/v1/:path*'}]},
  async headers(){return [{source:'/:path*',headers:Object.entries({
    'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','X-Content-Type-Options':'nosniff',
    'Permissions-Policy':'camera=(), microphone=(), geolocation=()',
    'Content-Security-Policy':"default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"+(process.env.NODE_ENV==='development'?" 'unsafe-eval'":"")+"; frame-ancestors 'none'; form-action 'self'; object-src 'none'; base-uri 'self'"
  }).map(([key,value])=>({key,value}))}]},
  devIndicators:false
}
export default config
