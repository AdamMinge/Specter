import { svelte } from '@sveltejs/vite-plugin-svelte'
import { svelteTesting } from '@testing-library/svelte/vite'
import { defineConfig } from 'vitest/config'

// The dev server forwards the API (and its WebSocket) to a running Specter (`specter --serve-only`):
//   SPECTER_DEV_API=http://127.0.0.1:<port>  SPECTER_DEV_TOKEN=<token>
// The app only accepts its own Host and Origin, so both are rewritten; the token is added as the header the app
// accepts, since its cookie belongs to the app's port. Keep the dev server on localhost: whoever reaches it can run
// scripts.
const api = process.env.SPECTER_DEV_API
const apiOrigin = api ? new URL(api).origin : ''
const token = process.env.SPECTER_DEV_TOKEN

type Outgoing = { hasHeader(name: string): boolean; setHeader(name: string, value: string): void }
const proxy = api
  ? {
      '/api': {
        target: api,
        ws: true,
        changeOrigin: true,
        configure: (server: { on: (event: string, handler: (request: any) => void) => void }) => {
          const rewrite = (request: Outgoing) => {
            if (request.hasHeader('origin')) request.setHeader('origin', apiOrigin)
            if (token) request.setHeader('x-specter-token', token)
          }
          server.on('proxyReq', rewrite)
          server.on('proxyReqWs', rewrite)
        },
      },
    }
  : undefined

// The build goes straight into the Python package, which serves it (see specter_app/server.py).
export default defineConfig({
  plugins: [svelte(), svelteTesting()],
  build: {
    outDir: '../packages/specter-app/src/specter_app/web_dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 900, // it is read from the disk, not over a network
  },
  server: { proxy },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    include: ['src/**/*.test.ts'],
    restoreMocks: true,
    css: { include: [/(tokens|app)\.css/] }, // read as text by the contrast test
  },
})
